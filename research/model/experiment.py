"""Model selection and evaluation with whole speakers held out."""
from __future__ import annotations

import pickle
import time
from hashlib import sha256
from itertools import product

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from .windows import build_windows, feature_names, label_classes

# D-071: every learned family next to the baselines. The last name in each tuple is the primary model,
# whose inner folds choose the window width that every variant then shares.
VARIANTS = {
    "N1_function": ("heuristic", "majority", "logistic", "random_forest", "svm", "lightgbm_position", "lightgbm"),
    "N2_direction": ("heuristic", "logistic_head", "logistic_head_eye", "random_forest_head",
                     "random_forest_head_eye", "lightgbm_head", "lightgbm_head_eye"),
}
BASELINES = ("heuristic", "majority")
FAMILIES = ("logistic", "random_forest", "svm", "lightgbm")
# Suffixes that keep only the first feature group (N1 hand position, N2 head pose).
REDUCED = ("_position", "_head")


def family(name: str) -> str:
    """'random_forest_head_eye' -> 'random_forest'; baselines return their own name."""
    return next((item for item in FAMILIES if name == item or name.startswith(item + "_")), name)


def uses_all_features(name: str) -> bool:
    return not name.endswith(REDUCED)


def grid(name: str, layer: str, cfg: dict) -> list[dict]:
    kind = family(name)
    if kind == "logistic":
        return [{"C": value} for value in cfg["logistic_c"]]
    if kind == "lightgbm":
        return [{"num_leaves": leaves, "min_child_samples": samples}
                for leaves, samples in product(cfg["tree_leaves"], cfg["tree_min_child_samples"])]
    if kind == "random_forest":
        return [{"min_samples_leaf": leaf, "max_features": features}
                for leaf, features in product(cfg["forest_min_samples_leaf"], cfg["forest_max_features"])]
    if kind == "svm":
        return [{"C": value} for value in cfg["svm_c"]]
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


def make_estimator(name: str, params: dict, cfg: dict):
    """One unfitted estimator per family; class weights are refitted on each training split."""
    kind, seed = family(name), cfg["seed"]
    impute = SimpleImputer(strategy="median", keep_empty_features=True)
    if kind == "logistic":
        return make_pipeline(impute, StandardScaler(),
                             LogisticRegression(**params, class_weight="balanced", max_iter=500, random_state=seed))
    if kind == "svm":
        # RBF kernel; decision scores become probabilities through a softmax (see _scores).
        return make_pipeline(impute, StandardScaler(),
                             SVC(**params, kernel="rbf", gamma="scale", class_weight="balanced", random_state=seed))
    if kind == "random_forest":
        return make_pipeline(impute, RandomForestClassifier(**params, n_estimators=cfg["forest_estimators"],
                                                            class_weight="balanced", random_state=seed, n_jobs=1))
    if kind != "lightgbm":
        raise ValueError(f"Unknown model {name}")
    from lightgbm import LGBMClassifier

    return LGBMClassifier(**params, class_weight="balanced", random_state=seed, n_jobs=1,
                          n_estimators=cfg["tree_estimators"], verbosity=-1, deterministic=True, force_col_wise=True)


def _scores(model, data: pd.DataFrame) -> np.ndarray:
    if hasattr(model, "predict_proba"):
        return model.predict_proba(data)
    raw = model.decision_function(data)
    raw = np.column_stack([-raw, raw]) if raw.ndim == 1 else raw
    raw = np.exp(raw - raw.max(axis=1, keepdims=True))
    return raw / raw.sum(axis=1, keepdims=True)


def fit_predict(name: str, layer: str, params: dict, train: pd.DataFrame, test: pd.DataFrame,
                classes: list[str], cfg: dict, timing: dict | None = None) -> tuple[np.ndarray, object | None]:
    """Return probabilities ordered like classes and the fitted estimator, if any.

    When `timing` is a dict it receives the fit and prediction seconds (every model uses one CPU thread).
    """
    started = time.perf_counter()
    if name in BASELINES:
        labels = _labels_for_rule(name, layer, params, train, test, cfg)
        if timing is not None:
            timing.update(fit_s=0.0, predict_s=time.perf_counter() - started)
        return (labels[:, None] == classes).astype(float), None

    features = feature_names(layer, cfg, full=uses_all_features(name))
    model = make_estimator(name, params, cfg)
    train_x, test_x = train[features], test[features]
    # Explicit feature selection keeps labels, participant IDs, scenarios and timestamps out of the estimator.
    model.fit(train_x, train["label"])
    fitted = time.perf_counter()
    columns = [list(model.classes_).index(label) for label in classes]
    probability = _scores(model, test_x)[:, columns]
    if timing is not None:
        timing.update(fit_s=fitted - started, predict_s=time.perf_counter() - fitted)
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
    if (table["collection"] == "D071").any():
        test = test[test["collection"] == "D071"]
    data = train[width]
    rows, fits = [], []
    for name in variants:
        score, params, oof = candidates[width] if name == primary else _tune(name, layer, data, classes, cfg)
        timing = {}
        probability, model = fit_predict(name, layer, params, data, test, classes, cfg, timing)
        confidence, threshold = probability.max(axis=1), None
        if name not in BASELINES:
            confidence, threshold = _selective(data, oof, probability, classes, cfg)
        columns = ["clip", "speaker", "natural", "speech_mode", "start_s", "end_s", "label", "state", "label_source", "collection"]
        result = test[columns].assign(layer=layer, model=name, prediction=labels_from(probability, classes),
                                      confidence=confidence, abstained=confidence < threshold if threshold is not None else False)
        rows.append(result)
        blob = pickle.dumps(model, protocol=5) if model is not None else b""
        fits.append({"layer": layer, "speaker": speaker, "model": name, "width_s": width, "params": params,
                     "inner_macro_f1": score, "training_speakers": sorted(data["speaker"].unique()),
                     "model_sha256": sha256(blob).hexdigest() if model is not None else None,
                     "model_bytes": len(blob), "fit_s": timing["fit_s"], "predict_s": timing["predict_s"],
                     "test_windows": len(test), "abstention_threshold": threshold})
    return rows, fits


def run_layer(clips, layer: str, cfg: dict) -> tuple[pd.DataFrame, list[dict]]:
    classes = label_classes(layer, cfg)
    tables = {width: build_windows(clips, layer, width, cfg) for width in cfg["window_s"]}
    primary = [clip for clip in clips if clip.collection == "D071"]
    speakers = sorted({clip.speaker for clip in primary or clips if clip.spans.get(layer)})
    rows, fits = [], []
    for speaker in speakers:
        fold_rows, fold_fits = _outer_fold(tables, speaker, layer, classes, cfg)
        rows.extend(fold_rows)
        fits.extend(fold_fits)
    return pd.concat(rows, ignore_index=True), fits
