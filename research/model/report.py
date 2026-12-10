"""Window, clip and speaker metrics on the held-out predictions."""
from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix

from eval.stats import match_events
from research.agreement_report import EPS, LAYERS

from .experiment import BASELINES
from .windows import label_classes

EVENT_CLASS = {"N1_function": "ADAPTOR_MANIPULATION", "N2_direction": "NOTES"}


def class_coverage(clips, layer: str, config: dict) -> dict:
    mapping = config["label_map"][layer]
    coverage = {name: {"speakers": set(), "seconds": 0.0} for name in label_classes(layer, config)}
    for clip in clips:
        for span in clip.spans.get(layer, []):
            if not span["ambiguous"]:
                name = mapping.get(span["final_label"], span["final_label"])
                coverage[name]["speakers"].add(clip.speaker)
                coverage[name]["seconds"] += span["end_s"] - span["start_s"]
    return {name: {"speakers": len(item["speakers"]), "seconds": round(item["seconds"], 3)}
            for name, item in coverage.items()}


def _ratio(num, denominator):
    return np.divide(num, denominator, out=np.zeros_like(num, dtype=float), where=denominator != 0)


def _f1(matrix):
    return _ratio(2 * np.diagonal(matrix, axis1=-2, axis2=-1), matrix.sum(axis=-1) + matrix.sum(axis=-2))


def _matrix(rows: pd.DataFrame, classes: list[str]) -> np.ndarray:
    return confusion_matrix(rows["label"], rows["prediction"], labels=classes)


def paired_interval(rows: pd.DataFrame, baseline: pd.DataFrame, classes: list[str], cfg: dict) -> tuple[list[float], list[float]]:
    by_speaker = sorted(rows["speaker"].unique())
    keys = ["speaker", "clip", "start_s", "end_s", "label"]
    if not rows[keys].reset_index(drop=True).equals(baseline[keys].reset_index(drop=True)):
        raise ValueError("Paired models must use the same held-out windows and labels")
    model = np.stack([_matrix(rows[rows["speaker"] == speaker], classes) for speaker in by_speaker])
    base = np.stack([_matrix(baseline[baseline["speaker"] == speaker], classes) for speaker in by_speaker])
    rng = np.random.default_rng(cfg["seed"])
    sample = rng.integers(len(model), size=(cfg["bootstrap_replicates"], len(model)))
    scores = _f1(model[sample].sum(axis=1)).mean(axis=1)
    baseline_scores = _f1(base[sample].sum(axis=1)).mean(axis=1)
    return np.quantile(scores, [0.025, 0.975]).tolist(), np.quantile(scores - baseline_scores, [0.025, 0.975]).tolist()


def _window_metrics(rows: pd.DataFrame, baseline: pd.DataFrame, classes: list[str], cfg: dict) -> dict:
    if rows.empty:
        return {"windows": 0}
    matrix = _matrix(rows, classes)
    diagonal, actual, predicted = matrix.diagonal(), matrix.sum(axis=1), matrix.sum(axis=0)
    precision, recall, f1 = _ratio(diagonal, predicted), _ratio(diagonal, actual), _f1(matrix)
    confidence, delta = paired_interval(rows, baseline, classes, cfg)
    covered = rows[~rows["abstained"]]
    covered_f1 = _f1(_matrix(covered, classes)) if not covered.empty else None
    by_speaker = {str(s): float(_f1(_matrix(g, classes)).mean()) for s, g in rows.groupby("speaker")}
    return {
        "windows": len(rows), "macro_f1": float(f1.mean()), "macro_f1_ci95": confidence, "delta_vs_heuristic_ci95": delta,
        "delta_vs_heuristic": float(f1.mean() - _f1(_matrix(baseline, classes)).mean()),
        "balanced_accuracy": float(recall[actual > 0].mean()), "confusion": matrix.tolist(),
        "classes": {name: {"precision": float(precision[i]), "recall": float(recall[i]), "f1": float(f1[i]),
                           "windows": int(actual[i]), "speakers": int(rows[rows["label"] == name]["speaker"].nunique())}
                    for i, name in enumerate(classes)},
        "coverage": len(covered) / len(rows),
        "covered_macro_f1": float(covered_f1.mean()) if covered_f1 is not None else None,
        "covered_class_f1": dict(zip(classes, covered_f1.tolist())) if covered_f1 is not None else None,
        "by_speaker_macro_f1": by_speaker,
        "speaker_macro_f1_median": float(np.median(list(by_speaker.values()))),
        "speaker_macro_f1_range": [min(by_speaker.values()), max(by_speaker.values())],
    }


def _append_span(spans: list[tuple], start: float, end: float, label: str) -> None:
    if spans and spans[-1][2] == label and abs(spans[-1][1] - start) <= EPS:
        start = spans.pop()[0]
    spans.append((start, end, label))


def clip_intervals(rows: pd.DataFrame, clip, layer: str, cfg: dict) -> tuple[list[tuple], list[tuple]]:
    """Split predictions at midpoints between adjacent window centres and align to unambiguous GOLD time."""
    rows = rows.sort_values("start_s")
    centres = ((rows["start_s"] + rows["end_s"]) / 2).to_numpy()
    # Score only time within the footprint of evaluated windows, including their first/last edges.
    first, last = float(rows["start_s"].iloc[0]), float(rows["end_s"].iloc[-1])
    edges = [first, *((centres[:-1] + centres[1:]) / 2), last]
    prediction = rows["prediction"].mask(rows["state"] == "unreviewed") if "state" in rows else rows["prediction"]
    cells = zip(edges, edges[1:], prediction)
    mapping = cfg["label_map"][layer]
    truth, pred = [], []
    for start, end, prediction in cells:
        if pd.isna(prediction):
            continue
        for span in clip.spans[layer]:
            lo, hi = max(start, span["start_s"]), min(end, span["end_s"])
            if hi - lo > EPS and not span["ambiguous"]:
                label = mapping.get(span["final_label"], span["final_label"])
                _append_span(truth, lo, hi, label)
                _append_span(pred, lo, hi, prediction)
    return truth, pred


def _event_label(layer: str, cfg: dict) -> str | None:
    target = EVENT_CLASS[layer]
    mapping = cfg["label_map"][layer]
    mapped = mapping.get(target, target)
    members = [label for label in LAYERS[layer] if mapping.get(label, label) == mapped]
    return mapped if len(members) == 1 else None


def _clip_metrics(rows: pd.DataFrame, clips: dict, layer: str, classes: list[str], cfg: dict) -> dict:
    clip_rows, event_counts = [], np.zeros(3, dtype=int)
    event = _event_label(layer, cfg)
    for clip_key, group in rows.groupby("clip"):
        truth, pred = clip_intervals(group, clips[clip_key], layer, cfg)
        duration = sum(b - a for a, b, _ in truth)
        if duration <= EPS:
            continue
        shares = []
        for spans in (truth, pred):
            total = defaultdict(float)
            for start, end, label in spans:
                total[label] += end - start
            shares.append(np.array([100 * total[c] / duration for c in classes]))
        entry = {"clip": clip_key, "scored_s": duration,
                 "gold_share_pct": dict(zip(classes, shares[0].tolist())),
                 "predicted_share_pct": dict(zip(classes, shares[1].tolist())),
                 "share_error_pp": dict(zip(classes, np.abs(shares[1] - shares[0]).tolist()))}
        if event:
            gold_events = [(a, b) for a, b, name in truth if name == event]
            model_events = [(a, b) for a, b, name in pred if name == event]
            tp, fp, fn, _ = match_events([a for a, _ in model_events], [a for a, _ in gold_events], cfg["event_tolerance_s"])
            event_counts += [tp, fp, fn]
            longest = [max((b - a for a, b in spans), default=0) for spans in (gold_events, model_events)]
            entry["longest_error_s"] = abs(longest[1] - longest[0])
            entry["rate_error_per_min"] = abs(len(model_events) - len(gold_events)) * 60 / duration
        clip_rows.append(entry)
    result = {"clips": len(clip_rows), "per_clip": clip_rows}
    if not clip_rows:
        return result
    result["share_mae_pp"] = {c: float(np.mean([row["share_error_pp"][c] for row in clip_rows])) for c in classes}
    result["share_spearman"] = {c: _share_correlation(clip_rows, c) for c in classes}
    if event:
        tp, fp, fn = [int(x) for x in event_counts]
        result["event"] = {"label": event, "tp": tp, "fp": fp, "fn": fn,
                           "onset_f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
                           "longest_mae_s": float(np.mean([row["longest_error_s"] for row in clip_rows])),
                           "rate_mae_per_min": float(np.mean([row["rate_error_per_min"] for row in clip_rows]))}
    return result


def _share_correlation(rows: list[dict], label: str) -> float | None:
    gold = pd.Series(row["gold_share_pct"][label] for row in rows)
    prediction = pd.Series(row["predicted_share_pct"][label] for row in rows)
    if gold.nunique() < 2 or prediction.nunique() < 2:
        return None
    rho = gold.rank().corr(prediction.rank())
    return float(rho) if np.isfinite(rho) else None


def gate(metrics: dict, layer: str, cfg: dict, *, synthetic: bool) -> dict:
    limits = cfg["gate"][layer]
    checks = {}
    for subset in ("all", "natural"):
        cohort = metrics[subset]
        window, clip = cohort["window"], cohort.get("covered_clip", cohort["clip"])
        classes = window.get("classes", {})
        share = clip.get("share_mae_pp", {})
        floor = limits["min_f1"]
        def max_error(value, limit):
            return value <= limit if value is not None and limit is not None else None

        checks[subset] = {
            "beats_heuristic_ci95": bool(window.get("delta_vs_heuristic_ci95", [0])[0] > 0),
            "speaker_coverage": bool(classes) and all(c["speakers"] >= cfg["min_speakers_per_class"] for c in classes.values()),
            "per_class_f1": all(c["f1"] >= floor[name] for name, c in classes.items())
            if classes and isinstance(floor, dict) and set(classes) == set(floor) else None,
            "class_share_error": max_error(max(share.values()) if share else None, limits["max_share_mae_pp"]),
        }
        if layer == "N2_direction" and _event_label(layer, cfg):
            checks[subset]["notes_duration_error"] = max_error(clip.get("event", {}).get("longest_mae_s"), limits["max_notes_mae_s"])
            checks[subset]["notes_rate_error"] = max_error(clip.get("event", {}).get("rate_mae_per_min"), limits["max_notes_events_mae_per_min"])
    values = [value for group in checks.values() for value in group.values()]
    status = "fail" if False in values else "pending" if None in values else "pass"
    return {"status": "synthetic_only" if synthetic else status, "checks": checks}


def layer_report(predictions: pd.DataFrame, clips: list, layer: str, cfg: dict, *, synthetic: bool) -> dict:
    classes = label_classes(layer, cfg)
    clips_by_key = {clip.key: clip for clip in clips}
    results = {model: {} for model in predictions["model"].unique()}
    for subset, rows in cohorts(predictions):
        eligible = rows[rows["state"] == "eligible"]
        baseline = eligible[eligible["model"] == "heuristic"]
        for model, by_subset in results.items():
            group = rows[rows["model"] == model]
            by_subset[subset] = {
                "window": _window_metrics(eligible[eligible["model"] == model], baseline, classes, cfg),
                "excluded": {str(state): int(n) for state, n in group[group["state"] != "eligible"]["state"].value_counts().items()},
                "clip": _clip_metrics(group, clips_by_key, layer, classes, cfg),
            }
            if group["abstained"].any():
                covered = group.assign(prediction=group["prediction"].mask(group["abstained"]))
                results[model][subset]["covered_clip"] = _clip_metrics(covered, clips_by_key, layer, classes, cfg)
        if layer == "N2_direction" and not eligible.empty:
            _eye_deltas(results, eligible, subset, classes, cfg)
    for model, metrics in results.items():
        if model not in BASELINES:
            metrics["gate"] = gate(metrics, layer, cfg, synthetic=synthetic)
    return results


def cohorts(predictions: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
    """Pooled, natural (S01 / free takes) and scripted (SC02 S02-S12 / on-screen prompt takes), never merged."""
    groups = [("all", predictions), ("natural", predictions[predictions["natural"]]),
              ("scripted", predictions[~predictions["natural"]])]
    if "speech_mode" in predictions and predictions["speech_mode"].str.startswith("read_").any():
        mode = predictions["speech_mode"]
        groups.extend([("read_baseline", predictions[mode == "read_baseline"]),
                       ("read_cued", predictions[mode == "read_cued"]),
                       ("reading", predictions[mode.str.startswith("read_")])])
    return groups


def _eye_deltas(results: dict, eligible: pd.DataFrame, subset: str, classes: list[str], cfg: dict) -> None:
    """RQ-N2 per family: head+eye minus head-only on the same windows, with a paired speaker interval."""
    for model in results:
        if not model.endswith("_head_eye"):
            continue
        head_name = model.removesuffix("_eye")
        head, eyes = (eligible[eligible["model"] == name] for name in (head_name, model))
        if head.empty or eyes.empty:
            continue
        _, interval = paired_interval(eyes, head, classes, cfg)
        eye_metrics = results[model][subset]["window"]
        eye_metrics["delta_vs_head_only"] = eye_metrics["macro_f1"] - results[head_name][subset]["window"]["macro_f1"]
        eye_metrics["delta_vs_head_only_ci95"] = interval
