"""Model selection and evaluation with whole speakers held out."""
from __future__ import annotations

from hashlib import sha256
from itertools import product
import pickle

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .windows import build_windows, feature_names, label_classes

VARIANTS = {
    "N1_function": ("heuristic", "majority", "logistic", "lightgbm_position", "lightgbm"),
    "N2_direction": ("heuristic", "lightgbm_head", "lightgbm_head_eye"),
}


def grid(name: str, layer: str, cfg: dict) -> list[dict]:
    if name == "logistic":
        return [{"C": value} for value in cfg["logistic_c"]]
    if name.startswith("lightgbm"):
        return [{"num_leaves": leaves, "min_child_samples": samples}
                for leaves, samples in product(cfg["tree_leaves"], cfg["tree_min_child_samples"])]
    if name == "heuristic" and layer == "N1_function":
        limits = cfg["n1_heuristic"]
        return [{"speed": speed, "near": near} for speed, near in product(limits["gesture_speed"], limits["near_distance"])]
    return [{}]


def _labels_for_rule(name: str, layer: str, params: dict, train: pd.DataFrame, test: pd.DataFrame, cfg: dict) -> np.ndarray:
    if name == "majority":
        return np.full(len(test), train["label"].value_counts().idxmax())
    if layer == "N2_direction":
        return test["legacy_label"].to_numpy()
    labels = np.select([test["n1_obs__max"].fillna(0) == 0,
                        test["rule_near_distance__min"] <= params["near"],
                        test["rule_above_speed__max"] > params["speed"]],
                       ["UNOBSERVABLE", "ADAPTOR_MANIPULATION", "GESTURE"], default="REST_OR_HOLD")
    mapping = cfg["label_map"][layer]
    return np.array([mapping.get(label, label) for label in labels])


def fit_predict(name: str, layer: str, params: dict, train: pd.DataFrame, test: pd.DataFrame,
                classes: list[str], cfg: dict) -> tuple[np.ndarray, object | None]:
    """Return probabilities ordered like classes and the fitted estimator, if any."""
    if name in {"heuristic", "majority"}:
        labels = _labels_for_rule(name, layer, params, train, test, cfg)
        return (labels[:, None] == classes).astype(float), None

    full = name not in {"lightgbm_head", "lightgbm_position"}
    features = feature_names(layer, cfg, full=full)
    if name == "logistic":
        model = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler(),
                              LogisticRegression(**params, class_weight="balanced", max_iter=500, random_state=cfg["seed"]))
    else:
        from lightgbm import LGBMClassifier

        model = LGBMClassifier(**params, class_weight="balanced", random_state=cfg["seed"], n_jobs=1,
                               n_estimators=cfg["tree_estimators"], verbosity=-1, deterministic=True, force_col_wise=True)
    train_x, test_x = train[features], test[features]
    # Explicit feature selection keeps labels, participant IDs, scenarios and timestamps out of the estimator.
    model.fit(train_x, train["label"])
    columns = [list(model.classes_).index(label) for label in classes]
    probability = model.predict_proba(test_x)[:, columns]
    return probability, model


def labels_from(probability: np.ndarray, classes: list[str]) -> np.ndarray:
    return np.asarray(classes)[probability.argmax(axis=1)]


def _require_classes(data: pd.DataFrame, classes: list[str]) -> None:
    if set(data["label"]) != set(classes):
        raise ValueError("A training split lacks an agreed class. Check speaker coverage before running LOSO.")


def _tune(name: str, layer: str, data: pd.DataFrame, classes: list[str], cfg: dict) -> tuple[float, dict, np.ndarray]:
    splits = list(GroupKFold(n_splits=cfg["inner_folds"]).split(data, groups=data["speaker"]))
    for fit, _ in splits:
        _require_classes(data.iloc[fit], classes)
    best = None
    for params in grid(name, layer, cfg):
        oof = np.zeros((len(data), len(classes)))
        for fit, valid in splits:
            oof[valid], _ = fit_predict(name, layer, params, data.iloc[fit], data.iloc[valid], classes, cfg)
        score = f1_score(data["label"], labels_from(oof, classes), labels=classes, average="macro", zero_division=0)
        if best is None or score > best[0]:
            best = (float(score), params, oof)
    if best is None:
        raise ValueError(f"The parameter grid for {name} is empty")
    return best


def _selective(train: pd.DataFrame, inner_probability: np.ndarray, outer_probability: np.ndarray,
               classes: list[str], cfg: dict) -> tuple[np.ndarray, float | None]:
    """Calibrate on inner out-of-fold predictions only; choose coverage using the same training speakers."""
    minimum = cfg.get("minimum_coverage")
    if minimum is None:
        return outer_probability.max(axis=1), None
    inner_calibrated, outer_calibrated = [], []
    for index, label in enumerate(classes):
        # A sigmoid on the one-vs-rest log odds (Platt-style calibration).
        inner = _log_odds(inner_probability[:, index])
        outer = _log_odds(outer_probability[:, index])
        sigmoid = LogisticRegression(random_state=cfg["seed"]).fit(inner, train["label"] == label)
        inner_calibrated.append(sigmoid.predict_proba(inner)[:, 1])
        outer_calibrated.append(sigmoid.predict_proba(outer)[:, 1])
    inner_conf = _chosen_confidence(inner_probability, inner_calibrated)
    outer_conf = _chosen_confidence(outer_probability, outer_calibrated)
    predictions = labels_from(inner_probability, classes)
    best = (-1.0, 0.0)
    for threshold in cfg["confidence_thresholds"]:
        kept = inner_conf >= threshold
        if kept.any() and kept.mean() >= minimum:
            score = f1_score(train.loc[kept, "label"], predictions[kept], labels=classes, average="macro", zero_division=0)
            best = max(best, (float(score), -threshold))  # prefer more coverage for tied scores
    return outer_conf, -best[1]


def _log_odds(column: np.ndarray) -> np.ndarray:
    clipped = np.clip(column, 1e-6, 1 - 1e-6)
    return np.log(clipped / (1 - clipped)).reshape(-1, 1)


def _chosen_confidence(raw: np.ndarray, columns: list[np.ndarray]) -> np.ndarray:
    calibrated = np.column_stack(columns)
    calibrated /= calibrated.sum(axis=1, keepdims=True)
    return calibrated[np.arange(len(raw)), raw.argmax(axis=1)]


def _outer_fold(tables: dict[float, pd.DataFrame], speaker: str, layer: str,
                classes: list[str], cfg: dict) -> tuple[list[pd.DataFrame], list[dict]]:
    variants = VARIANTS[layer]
    primary = variants[-1]
    train = {width: table[(table["speaker"] != speaker) & (table["state"] == "eligible")]
             for width, table in tables.items()}
    for frame in train.values():
        _require_classes(frame, classes)
    candidates = {width: _tune(primary, layer, data, classes, cfg) for width, data in train.items()}
    # One inner-selected width per outer fold and layer gives every variant exactly the same test windows.
    width = max(candidates, key=lambda value: (candidates[value][0], -value))
    table = tables[width]
    test = table[table["speaker"] == speaker]
    data = train[width]
    rows, fits = [], []
    for name in variants:
        score, params, oof = candidates[width] if name == primary else _tune(name, layer, data, classes, cfg)
        probability, model = fit_predict(name, layer, params, data, test, classes, cfg)
        confidence, threshold = probability.max(axis=1), None
        if name.startswith("lightgbm") or name == "logistic":
            confidence, threshold = _selective(data, oof, probability, classes, cfg)
        columns = ["clip", "speaker", "natural", "start_s", "end_s", "label", "state"]
        result = test[columns].assign(layer=layer, model=name, prediction=labels_from(probability, classes),
                                      confidence=confidence, abstained=confidence < threshold if threshold is not None else False)
        rows.append(result)
        fits.append({"layer": layer, "speaker": speaker, "model": name, "width_s": width, "params": params,
                     "inner_macro_f1": score, "training_speakers": sorted(data["speaker"].unique()),
                     "model_sha256": sha256(pickle.dumps(model, protocol=5)).hexdigest() if model is not None else None,
                     "abstention_threshold": threshold})
    return rows, fits


def run_layer(clips, layer: str, cfg: dict) -> tuple[pd.DataFrame, list[dict]]:
    classes = label_classes(layer, cfg)
    tables = {width: build_windows(clips, layer, width, cfg) for width in cfg["window_s"]}
    speakers = sorted({clip.speaker for clip in clips})
    rows, fits = [], []
    for speaker in speakers:
        fold_rows, fold_fits = _outer_fold(tables, speaker, layer, classes, cfg)
        rows.extend(fold_rows)
        fits.extend(fold_fits)
    return pd.concat(rows, ignore_index=True), fits
