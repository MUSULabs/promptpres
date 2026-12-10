"""D-071 "why chosen / why not chosen" table for each N1/N2 task.

The selection rule is fixed in the config (`selection`) before any real result:
1. A candidate must beat the rule baseline: the paired speaker-cluster 95% interval of
   (model macro-F1 - rule macro-F1) is above 0 on the selection cohort (natural takes) and on all takes.
2. Among those, the highest natural macro-F1 is the best model.
3. Every candidate whose paired interval of (best - candidate) on natural takes includes 0 is tied with it;
   the simplest tied model is chosen (simplicity order from the config, then fewer feature groups).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .experiment import BASELINES, family, uses_all_features
from .report import cohorts, paired_interval
from .windows import label_classes

COHORT_NAMES = {"natural": "natural takes", "scripted": "scripted takes", "all": "all takes",
                "read_baseline": "baseline reading", "read_cued": "cued reading", "reading": "all reading takes"}


def costs(folds: list[dict]) -> dict[str, dict]:
    """Inference time per 1000 windows (one CPU thread) and the median pickled model size per model."""
    table = pd.DataFrame(folds)
    if table.empty:
        return {}
    out = {}
    for (layer, model), group in table.groupby(["layer", "model"]):
        windows = group["test_windows"].sum()
        out.setdefault(layer, {})[model] = {
            "predict_ms_per_1000_windows": float(1000 * 1000 * group["predict_s"].sum() / windows) if windows else None,
            "fit_s_median": float(group["fit_s"].median()),
            "model_kb_median": float(group["model_bytes"].median() / 1024),
        }
    return out


def _simplicity(model: str, cfg: dict, cost: dict) -> tuple:
    order = cfg["selection"]["simplicity_order"]
    kind = family(model)
    rank = order.index(kind) if kind in order else len(order)
    return rank, uses_all_features(model), cost.get(model, {}).get("model_kb_median") or 0.0


def _window(metrics: dict, model: str, cohort: str) -> dict:
    return metrics[model].get(cohort, {}).get("window", {})


def _beats_rule(metrics: dict, model: str, cohort: str) -> bool:
    return all(_window(metrics, model, name).get("delta_vs_heuristic_ci95", [0])[0] > 0 for name in (cohort, "all"))


def _rows(predictions: pd.DataFrame, cohort: str, model: str) -> pd.DataFrame:
    chosen = dict(cohorts(predictions))[cohort]
    return chosen[(chosen["state"] == "eligible") & (chosen["model"] == model)]


def decide(metrics: dict, predictions: pd.DataFrame, layer: str, cfg: dict, cost: dict) -> dict:
    """Return the chosen model and one plain reason for every model."""
    cohort = cfg["selection"]["cohort"]
    classes = label_classes(layer, cfg)
    learned = [model for model in metrics if model not in BASELINES]
    passing = [model for model in learned if _beats_rule(metrics, model, cohort)]
    reasons, gap = {}, {}
    for model in metrics:
        if model in BASELINES:
            reasons[model] = ("baseline", "reference baseline in the same label space (not a candidate)")
    for model in sorted(set(learned) - set(passing)):
        low = [_window(metrics, model, name).get("delta_vs_heuristic_ci95", [None])[0] for name in (cohort, "all")]
        reasons[model] = ("not chosen", (f"does not beat the rule: lower 95% bound of (model - rule) macro-F1 is "
                                         f"{_num(low[0])} on {COHORT_NAMES[cohort]} and {_num(low[1])} on all takes (needs > 0)"))
    if not passing:
        return {"chosen": None, "best": None, "rule": _rule_text(cfg), "reasons": _reason_rows(reasons, metrics, cohort, classes)}

    best = max(passing, key=lambda model: _window(metrics, model, cohort)["macro_f1"])
    best_rows = _rows(predictions, cohort, best)
    for model in passing:
        gap[model] = [0.0, 0.0] if model == best else paired_interval(best_rows, _rows(predictions, cohort, model), classes, cfg)[1]
    tied = [model for model in passing if gap[model][0] <= 0]
    chosen = min(tied, key=lambda model: _simplicity(model, cfg, cost))
    for model in passing:
        reasons[model] = _passing_reason(model, best, chosen, gap[model], cohort)
    return {"chosen": chosen, "best": best, "rule": _rule_text(cfg), "best_minus_model_ci95": gap,
            "reasons": _reason_rows(reasons, metrics, cohort, classes)}


def _passing_reason(model: str, best: str, chosen: str, gap: list[float], cohort: str) -> tuple[str, str]:
    where = COHORT_NAMES[cohort]
    interval = f"[{_num(gap[0])}, {_num(gap[1])}]"
    if model == chosen and model == best:
        return "chosen", f"beats the rule and has the highest macro-F1 on {where}; no simpler model is tied with it"
    if model == chosen:
        return "chosen", f"beats the rule and is tied with {best} on {where} (best - this {interval} includes 0) but is simpler"
    if model == best:
        return "not chosen", f"highest macro-F1 on {where}, but the simpler {chosen} is statistically tied with it"
    if gap[0] <= 0:
        return "not chosen", f"tied with {best} on {where} (best - this {interval}) but {chosen} is simpler"
    return "not chosen", f"beats the rule but is worse than {best} on {where}: best - this {interval} is above 0"


def _reason_rows(reasons: dict, metrics: dict, cohort: str, classes: list[str]) -> dict:
    out = {}
    for model, (verdict, text) in reasons.items():
        per_class = _window(metrics, model, cohort).get("classes", {})
        if per_class:
            weakest = min(classes, key=lambda name: per_class[name]["f1"])
            text += f"; weakest class on {COHORT_NAMES[cohort]}: {weakest} (F1 {_num(per_class[weakest]['f1'])})"
        out[model] = {"verdict": verdict, "reason": text}
    return out


def _rule_text(cfg: dict) -> str:
    return (f"beat the rule on {cfg['selection']['cohort']} and all takes (paired 95% CI > 0); highest "
            f"{cfg['selection']['cohort']} macro-F1; simplest statistically tied model wins "
            f"(order {', '.join(cfg['selection']['simplicity_order'])}, then fewer feature groups)")


def _num(value) -> str:
    return "n/a" if value is None or (isinstance(value, float) and not np.isfinite(value)) else f"{value:.3f}"


def _ci(window: dict, key: str = "macro_f1", interval: str = "macro_f1_ci95") -> str:
    if key not in window:
        return "n/a"
    low, high = window.get(interval, [None, None])
    return f"{_num(window[key])} [{_num(low)}, {_num(high)}]"


def compare_layers(report_layers: dict, predictions: pd.DataFrame, folds: list[dict], cfg: dict) -> dict:
    cost = costs(folds)
    out = {}
    for layer, item in report_layers.items():
        if item.get("status") != "evaluated":
            out[layer] = {"status": item.get("status"), "chosen": None}
            continue
        rows = predictions[predictions["layer"] == layer]
        decision = decide(item["models"], rows, layer, cfg, cost.get(layer, {}))
        out[layer] = {"status": "evaluated", **decision, "costs": cost.get(layer, {})}
    return out


def markdown(report_layers: dict, comparison: dict, cfg: dict, *, synthetic: bool) -> str:
    lines = ["# Model comparison: why chosen / why not chosen", ""]
    if synthetic:
        lines += [("**SYNTHETIC DATA. These numbers only show that the code runs; they are not results "
                   "and say nothing about real accuracy.**"), ""]
    for layer, decision in comparison.items():
        lines += [f"## {layer}", ""]
        if decision.get("status") != "evaluated":
            lines += [f"Not evaluated: {decision.get('status')} (class coverage too low).", ""]
            continue
        lines += _layer_markdown(report_layers[layer]["models"], decision, layer, cfg)
    return "\n".join(lines) + "\n"


def _layer_markdown(metrics: dict, decision: dict, layer: str, cfg: dict) -> list[str]:
    classes = label_classes(layer, cfg)
    cohort = cfg["selection"]["cohort"]
    lines = [f"Selection rule: {decision['rule']}.", "",
             f"Chosen: **{decision['chosen'] or 'none (no learned model beats the rule)'}**", "",
             ("| Model | Verdict | Natural macro-F1 [95% CI] | Scripted macro-F1 [95% CI] | All macro-F1 [95% CI] "
              "| Natural - rule [95% CI] | ms / 1000 windows | Size KB | Reason |"),
             "|---|---|---|---|---|---|---|---|---|"]
    for model in metrics:
        cost = decision["costs"].get(model, {})
        delta = _ci(_window(metrics, model, cohort), "delta_vs_heuristic", "delta_vs_heuristic_ci95")
        reason = decision["reasons"].get(model, {})
        lines.append(f"| {model} | {reason.get('verdict', '')} | {_ci(_window(metrics, model, 'natural'))} "
                     f"| {_ci(_window(metrics, model, 'scripted'))} | {_ci(_window(metrics, model, 'all'))} "
                     f"| {delta if model != 'heuristic' else '-'} | {_num(cost.get('predict_ms_per_1000_windows'))} "
                     f"| {_num(cost.get('model_kb_median'))} | {reason.get('reason', '')} |")
    reading_groups = ("read_baseline", "read_cued", "reading")
    has_reading = any(name in group for group in metrics.values() for name in reading_groups)
    if has_reading:
        lines += ["", "### Reading cohorts", "", "| Model | Baseline reading F1 | Cued reading F1 | All reading F1 |",
                  "|---|---|---|---|"]
        for model in metrics:
            values = " | ".join(_ci(_window(metrics, model, name)) for name in reading_groups)
            lines.append(f"| {model} | {values} |")
    cohorts = ("natural", "scripted", *reading_groups) if has_reading else ("natural", "scripted")
    lines += ["", "### Per-class F1", "", "| Model | Takes | " + " | ".join(classes) + " |",
              "|---|---|" + "---|" * len(classes)]
    for model in metrics:
        for name in cohorts:
            per_class = _window(metrics, model, name).get("classes", {})
            values = " | ".join(_num(per_class.get(label, {}).get("f1")) for label in classes)
            lines.append(f"| {model} | {name} | {values} |")
    lines += ["", "### Confusion matrices (rows = reference label, columns = prediction)", ""]
    for model in metrics:
        for name in cohorts:
            matrix = _window(metrics, model, name).get("confusion")
            if matrix:
                lines += [f"**{model}, {COHORT_NAMES[name]}**", "", "| Reference \\ predicted | " + " | ".join(classes) + " |",
                          "|---|" + "---|" * len(classes)]
                lines += [f"| {label} | " + " | ".join(str(v) for v in row) + " |" for label, row in zip(classes, matrix)]
                lines.append("")
    return lines
