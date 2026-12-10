"""D-089: compare the primary run (pose full) with the declared ablation run (pose lite).

Both runs must use the same locked config and the same inputs except the landmark model files. For each layer the
model chosen in the full run is compared on the windows eligible in both runs, per cohort, with the same paired
speaker-cluster bootstrap the runner uses (`report.paired_interval`). The lite run never chooses anything.

    python -m research.model.pose_ablation --full <out-full> --lite <out-lite> --config <private-locked.yaml> --out <private>/pose_ablation
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import yaml

from promptpres_shared.json_files import atomic_json
from research.features.provenance import params_hash

from .report import _f1, _matrix, cohorts, paired_interval
from .windows import label_classes

KEYS = ["speaker", "clip", "start_s", "end_s", "label"]


def _run(folder: Path) -> tuple[dict, dict, pd.DataFrame]:
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    comparison = json.loads((folder / "comparison.json").read_text(encoding="utf-8"))
    return report, comparison, pd.read_csv(folder / "predictions.csv")


def _check(full: dict, lite: dict, cfg: dict) -> None:
    if not {full["config_sha256"], lite["config_sha256"]} == {params_hash(cfg)}:
        raise ValueError("Both runs must use the given locked config")
    pose = [r["inputs"].get("landmark_models", "") for r in (full, lite)]
    if "pose_landmarker_full" not in pose[0] or "pose_landmarker_lite" not in pose[1]:
        raise ValueError(f"Expected a pose full run and a pose lite run, got: {pose}")
    same = [{k: v for k, v in r["inputs"].items() if k != "landmark_models"} for r in (full, lite)]
    if same[0] != same[1]:
        diff = sorted(k for k in same[0].keys() | same[1].keys() if same[0].get(k) != same[1].get(k))
        raise ValueError(f"The runs differ in more than the pose model: {', '.join(diff)}")


def compare(full_dir: Path, lite_dir: Path, cfg: dict) -> dict:
    (full, decisions, full_pred), (lite, _, lite_pred) = _run(full_dir), _run(lite_dir)
    _check(full, lite, cfg)
    result = {"pose_full": full["inputs"]["landmark_models"], "pose_lite": lite["inputs"]["landmark_models"], "layers": {}}
    for layer, decision in decisions.items():
        model = decision.get("chosen")
        if not model:
            result["layers"][layer] = {"status": decision.get("status"), "note": "no model chosen in the full run"}
            continue
        classes = label_classes(layer, cfg)
        pick = {name: p[(p["layer"] == layer) & (p["model"] == model) & (p["state"] == "eligible")]
                for name, p in (("full", full_pred), ("lite", lite_pred))}
        rows = {}
        for (cohort, a), (_, b) in zip(cohorts(pick["full"]), cohorts(pick["lite"])):
            both = a[KEYS + ["prediction"]].merge(b[KEYS + ["prediction"]], on=KEYS, suffixes=("_full", "_lite"))
            if both.empty:
                continue
            both = both.sort_values(KEYS).reset_index(drop=True)
            fa, fb = (both[KEYS].assign(prediction=both[f"prediction_{s}"]) for s in ("full", "lite"))
            ci_full, delta = paired_interval(fa, fb, classes, cfg)
            ci_lite, _ = paired_interval(fb, fb, classes, cfg)
            rows[cohort] = {
                "windows_both": len(both), "windows_full_only": len(a) - len(both), "windows_lite_only": len(b) - len(both),
                "speakers": int(both["speaker"].nunique()),
                "macro_f1_full": float(_f1(_matrix(fa, classes)).mean()), "macro_f1_full_ci95": ci_full,
                "macro_f1_lite": float(_f1(_matrix(fb, classes)).mean()), "macro_f1_lite_ci95": ci_lite,
                "full_minus_lite_ci95": delta}
        result["layers"][layer] = {"model": model, "cohorts": rows}
    return result


def markdown(result: dict) -> str:
    lines = ["# Pose lite vs full (D-089)", "", f"- full: `{result['pose_full']}`", f"- lite: `{result['pose_lite']}`",
             "- Same chosen model, same windows (eligible in both runs), paired speaker bootstrap 95% interval.", ""]
    for layer, data in result["layers"].items():
        lines += [f"## {layer}", ""]
        if "cohorts" not in data:
            lines += [data["note"], ""]
            continue
        lines += [f"Model: `{data['model']}`", "", "| Cohort | Windows | Speakers | macro-F1 full | macro-F1 lite | full − lite (95% CI) |",
                  "|---|---:|---:|---:|---:|---|"]
        for cohort, r in data["cohorts"].items():
            lo, hi = r["full_minus_lite_ci95"]
            lines.append(f"| {cohort} | {r['windows_both']} | {r['speakers']} | {r['macro_f1_full']:.3f} | "
                         f"{r['macro_f1_lite']:.3f} | {lo:+.3f} to {hi:+.3f} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for flag in ("--full", "--lite", "--config", "--out"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(argv)
    result = compare(args.full, args.lite, yaml.safe_load(args.config.read_text(encoding="utf-8")))
    args.out.mkdir(parents=True)
    atomic_json(args.out / "pose_ablation.json", result)
    (args.out / "pose_ablation.md").write_text(markdown(result), encoding="utf-8")
    print(f"Saved pose ablation: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
