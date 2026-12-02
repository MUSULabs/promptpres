"""S3 event metrics per cohort, speaker-cluster intervals and the "why chosen / why not chosen" table."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .experiment import LEARNED, RULES

BASELINE = "transcript_rule"
COHORT_NAMES = {"natural": "natural takes", "scripted": "scripted takes", "all": "all takes",
                "read_baseline": "baseline reading", "read_cued": "cued reading", "reading": "all reading takes"}


def cohorts(rows: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
    groups = [("all", rows), ("natural", rows[rows["natural"]]), ("scripted", rows[~rows["natural"]])]
    if "speech_mode" in rows and rows["speech_mode"].str.startswith("read_").any():
        mode = rows["speech_mode"]
        groups.extend([("read_baseline", rows[mode == "read_baseline"]), ("read_cued", rows[mode == "read_cued"]),
                       ("reading", rows[mode.str.startswith("read_")])])
    return groups


def _f1(counts: np.ndarray) -> np.ndarray:
    tp, fp, fn = counts[..., 0], counts[..., 1], counts[..., 2]
    denominator = 2 * tp + fp + fn
    return np.divide(2 * tp, denominator, out=np.zeros_like(denominator, dtype=float), where=denominator > 0)


def _per_speaker(rows: pd.DataFrame, speakers: list[str]) -> np.ndarray:
    sums = rows.groupby("speaker")[["tp", "fp", "fn"]].sum()
    return sums.reindex(speakers, fill_value=0).to_numpy()


def intervals(rows: pd.DataFrame, baseline: pd.DataFrame, cfg: dict) -> tuple[list[float], list[float]]:
    """Speaker-cluster bootstrap: 95% interval of event F1 and of (F1 - baseline F1) on the same clips."""
    if sorted(rows["clip"]) != sorted(baseline["clip"]):
        raise ValueError("Paired detectors must be scored on the same clips")
    speakers = sorted(rows["speaker"].unique())
    model, base = _per_speaker(rows, speakers), _per_speaker(baseline, speakers)
    rng = np.random.default_rng(cfg["seed"])
    sample = rng.integers(len(speakers), size=(cfg["bootstrap_replicates"], len(speakers)))
    scores, base_scores = _f1(model[sample].sum(axis=1)), _f1(base[sample].sum(axis=1))
    return np.quantile(scores, [0.025, 0.975]).tolist(), np.quantile(scores - base_scores, [0.025, 0.975]).tolist()


def metrics(rows: pd.DataFrame, baseline: pd.DataFrame, cfg: dict) -> dict:
    if rows.empty:
        return {"clips": 0}
    tp, fp, fn = (int(rows[name].sum()) for name in ("tp", "fp", "fn"))
    error = (rows["n_pred"] - rows["n_gold"]).abs()
    f1_ci, delta_ci = intervals(rows, baseline, cfg)
    f1 = float(_f1(np.array([tp, fp, fn])))
    return {"clips": len(rows), "speakers": int(rows["speaker"].nunique()), "tp": tp, "fp": fp, "fn": fn,
            "gold_events": int(rows["n_gold"].sum()), "predicted_events": int(rows["n_pred"].sum()),
            "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None,
            "f1": f1, "f1_ci95": f1_ci,
            "delta_vs_transcript_rule": f1 - float(_f1(baseline[["tp", "fp", "fn"]].sum().to_numpy())),
            "delta_vs_transcript_rule_ci95": delta_ci,
            "false_alarms_per_clip": float(rows["fp"].mean()),
            "false_alarms_per_min": float(rows["fp"].sum() / rows["minutes"].sum()),
            "count_mae_per_clip": float(error.mean()),
            "count_mae_per_min": float((error / rows["minutes"]).mean())}


def evaluate(rows: pd.DataFrame, cfg: dict) -> dict:
    out = {}
    for name, part in cohorts(rows):
        baseline = part[part["model"] == BASELINE]
        for model in part["model"].unique():
            out.setdefault(model, {})[name] = metrics(part[part["model"] == model], baseline, cfg)
    return out


def costs(rows: pd.DataFrame, fits: list[dict], info: dict) -> dict:
    minutes = rows.drop_duplicates("clip")["minutes"].sum()
    out = {item["model"]: {"ms_per_audio_min": 1000 * item["predict_s"] / minutes, "model_kb": 0.0,
                           "note": "transcript rule time only; Whisper (and VAD) run before it"}
           for item in info["rule_costs"]}
    table = pd.DataFrame(fits)
    for model, group in table.groupby("model"):
        out[model] = {"ms_per_audio_min": 1000 * group["predict_s"].sum() / minutes,
                      "model_kb": float(group["model_bytes"].median() / 1024),
                      "note": f"plus audio features {info['feature_s_per_audio_min']:.2f} s per audio minute"}
    return out


def _beats_rule(results: dict, model: str, cohort: str) -> bool:
    return all(results[model].get(name, {}).get("delta_vs_transcript_rule_ci95", [0])[0] > 0 for name in (cohort, "all"))


def decide(results: dict, rows: pd.DataFrame, cfg: dict) -> dict:
    cohort = cfg["selection"]["cohort"]
    part = dict(cohorts(rows))[cohort]
    learned = [model for model in LEARNED if model in results]
    passing = [model for model in learned if _beats_rule(results, model, cohort)]
    reasons = {model: ("baseline", "current S3 rule (not a candidate)") for model in RULES if model in results}
    for model in sorted(set(learned) - set(passing)):
        low = [results[model].get(name, {}).get("delta_vs_transcript_rule_ci95", [None])[0] for name in (cohort, "all")]
        reasons[model] = ("not chosen", (f"does not beat the transcript rule: lower 95% bound of the F1 difference is "
                                         f"{_num(low[0])} on {COHORT_NAMES[cohort]} and {_num(low[1])} on all takes (needs > 0)"))
    if not passing:
        return {"chosen": None, "best": None, "reasons": _with_errors(reasons, results, cohort)}
    best = max(passing, key=lambda model: results[model][cohort]["f1"])
    gap = {model: [0.0, 0.0] if model == best else
           intervals(part[part["model"] == best], part[part["model"] == model], cfg)[1] for model in passing}
    order = cfg["selection"]["simplicity_order"]
    chosen = min((model for model in passing if gap[model][0] <= 0), key=order.index)
    for model in passing:
        reasons[model] = _passing_reason(model, best, chosen, gap[model], cohort)
    return {"chosen": chosen, "best": best, "best_minus_model_ci95": gap, "reasons": _with_errors(reasons, results, cohort)}


def _passing_reason(model: str, best: str, chosen: str, gap: list[float], cohort: str) -> tuple[str, str]:
    where, interval = COHORT_NAMES[cohort], f"[{_num(gap[0])}, {_num(gap[1])}]"
    if model == chosen:
        return "chosen", ("beats the transcript rule and has the highest F1 on " + where if model == best else
                          f"beats the transcript rule and is tied with {best} on {where} (best - this {interval}) but is simpler")
    if model == best:
        return "not chosen", f"highest F1 on {where}, but the simpler {chosen} is statistically tied with it"
    if gap[0] <= 0:
        return "not chosen", f"tied with {best} on {where} (best - this {interval}) but {chosen} is simpler"
    return "not chosen", f"beats the transcript rule but is worse than {best} on {where}: best - this {interval} is above 0"


def _with_errors(reasons: dict, results: dict, cohort: str) -> dict:
    out = {}
    for model, (verdict, text) in reasons.items():
        item = results[model].get(cohort, {})
        if item.get("clips"):
            text += (f"; on {COHORT_NAMES[cohort]} it misses {item['fn']} of {item['gold_events']} fillers and "
                     f"raises {item['false_alarms_per_min']:.2f} false alarms per minute")
        out[model] = {"verdict": verdict, "reason": text}
    return out


def _num(value) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def _ci(item: dict, key: str, interval: str) -> str:
    if key not in item:
        return "n/a"
    low, high = item[interval]
    return f"{_num(item[key])} [{_num(low)}, {_num(high)}]"


def markdown(results: dict, decision: dict, cost: dict, info: dict, *, synthetic: bool) -> str:
    lines = ["# S3 filled-pause detectors: why chosen / why not chosen", ""]
    if synthetic:
        lines += [("**SYNTHETIC AUDIO. These numbers only show that the code runs; they are not results and say "
                   "nothing about real accuracy.**"), ""]
    lines += [(f"Target: filled pauses only ({info['windows']} candidate windows, {info['filler_windows']} filler windows; "
               f"{info.get('lexical_events_left_out', 0)} contextual verbal-tic events left out). "
               "Matching: one-to-one by start time within the configured tolerance."), "",
              f"Chosen: **{decision['chosen'] or 'none (no detector beats the transcript rule)'}**", "",
              ("| Detector | Verdict | Natural F1 [95% CI] | Scripted F1 [95% CI] | All F1 [95% CI] | Natural - rule [95% CI] "
               "| ms per audio min | Size KB | Reason |"), "|---|---|---|---|---|---|---|---|---|"]
    for model, item in results.items():
        reason, spend = decision["reasons"].get(model, {}), cost.get(model, {})
        delta = _ci(item.get("natural", {}), "delta_vs_transcript_rule", "delta_vs_transcript_rule_ci95")
        lines.append(f"| {model} | {reason.get('verdict', '')} | {_ci(item.get('natural', {}), 'f1', 'f1_ci95')} "
                     f"| {_ci(item.get('scripted', {}), 'f1', 'f1_ci95')} | {_ci(item.get('all', {}), 'f1', 'f1_ci95')} "
                     f"| {delta if model != BASELINE else '-'} | {_num(spend.get('ms_per_audio_min'))} "
                     f"| {_num(spend.get('model_kb'))} | {reason.get('reason', '')} |")
    lines += ["", "### Event errors", "", ("| Detector | Takes | Precision | Recall | F1 | False alarms / clip "
              "| False alarms / min | Count error / clip | Count error / min | Human events | Predicted events |"),
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for model, item in results.items():
        for name in ("natural", "scripted", "read_baseline", "read_cued", "reading", "all"):
            row = item.get(name, {})
            if row.get("clips"):
                lines.append(f"| {model} | {name} | {_num(row['precision'])} | {_num(row['recall'])} | {_num(row['f1'])} "
                             f"| {_num(row['false_alarms_per_clip'])} | {_num(row['false_alarms_per_min'])} "
                             f"| {_num(row['count_mae_per_clip'])} | {_num(row['count_mae_per_min'])} "
                             f"| {row['gold_events']} | {row['predicted_events']} |")
    lines += ["", "Time notes: " + "; ".join(f"{model}: {item['note']}" for model, item in cost.items()), ""]
    return "\n".join(lines)
