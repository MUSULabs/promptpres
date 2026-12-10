"""D-082: the main result on the audit speakers' T0 windows, scored against two truths side by side.

The experiment scores every T0 window against the owner-reviewed labels (AUTO_REVIEWED). On the audit speakers
(N03, N08, N13) A2 and A3 also labelled the same takes blind; research.field_audit turns that pair into a
consensus. This post-hoc report re-scores the same held-out predictions with the consensus as truth, so the
thesis can show how much the main number depends on reviewed labels. It reads the run's predictions.csv only;
training, folds and the main report are unchanged.

    python -m research.model.audit_cohort --predictions <run>/predictions.csv --audit <D071/audit/v1>
        [--config <locked experiment yaml>]

A window counts for a model when it is eligible under both truths (more than half its time one clean label, no
ambiguous time), so both columns use exactly the same windows. Output beside the run: audit_cohort.md and
audit_cohort.json (refuses to overwrite).

The consensus is written per blind id (what A2 and A3 saw), while the runner names a main D-071 clip by its source
clip id (research.model.d071: the intake clip the owner reviewed). The audit folder's manifest.csv maps one to the
other; its T0 clips are whole takes (source_offset_s = 0), so the times need no shift.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pandas as pd
import yaml

from eval.stats import cohen_kappa
from research.field_audit import plain
from research.validate_labels import PRIMARY_LAYERS, load_records

from .__main__ import CONFIG
from .report import _f1, _matrix
from .windows import label_classes, window_label


def consensus_spans(records: list[dict], clip_of: dict[str, str] | None = None) -> dict[tuple[str, str], list[dict]]:
    """(clip key, layer) -> consensus pieces. clip_of maps a blind id to the clip key the runner uses."""
    spans = {}
    for rec in records:
        if rec.get("record_role") == "consensus" and rec.get("layer") in PRIMARY_LAYERS:
            key = (clip_of or {}).get(rec["blind_id"], rec["blind_id"])
            spans.setdefault((key, rec["layer"]), []).append(rec)
    return spans


def clip_keys(manifest: Path) -> dict[str, str]:
    """blind id -> source clip id from the field_audit manifest.csv. Refuses a clip that does not start at 0 s,
    because the consensus times would then need a shift."""
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    shifted = [row["blind_id"] for row in rows if float(row["source_offset_s"]) != 0]
    if shifted:
        raise ValueError(f"audit clips must be whole takes (source_offset_s = 0): {', '.join(shifted)}")
    return {row["blind_id"]: row["source_clip_id"] for row in rows}


def scores(rows: pd.DataFrame, classes: list[str]) -> dict:
    if rows.empty:
        return {"windows": 0}
    f1 = _f1(_matrix(rows, classes))
    # support: truth windows per class. A class with no support on these few clips scores 0 in macro-F1 (the same
    # formula as the main report), so read macro-F1 here next to the support, not against the main result.
    return {"windows": len(rows), "macro_f1": float(f1.mean()),
            "cohen_kappa": float(cohen_kappa(list(rows["label"]), list(rows["prediction"]), classes)),
            "class_f1": dict(zip(classes, map(float, f1))),
            "support": {label: int((rows["label"] == label).sum()) for label in classes}}


def build(predictions: pd.DataFrame, consensus: list[dict], config: dict, clip_of: dict[str, str] | None = None) -> dict:
    truth = consensus_spans(consensus, clip_of)
    blinds = {blind for blind, _ in truth}
    out = {"clips": sorted(blinds), "layers": {}}
    for layer in PRIMARY_LAYERS:
        rows = predictions[(predictions["layer"] == layer) & predictions["clip"].isin(blinds)]
        if rows.empty:
            out["layers"][layer] = {"status": "no audit windows in this run"}
            continue
        mapping, classes = config["label_map"][layer], label_classes(layer, config)
        judged = [window_label(truth.get((clip, layer), []), start, end, mapping)
                  for clip, start, end in zip(rows["clip"], rows["start_s"], rows["end_s"])]
        rows = rows.assign(consensus_label=[label for label, _ in judged], consensus_state=[s for _, s in judged])
        both = rows[(rows["state"] == "eligible") & (rows["consensus_state"] == "eligible")]
        models = {}
        for model, group in both.groupby("model", sort=True):
            models[model] = {"reviewed_truth": scores(group, classes),
                             "consensus_truth": scores(group.assign(label=group["consensus_label"]), classes),
                             "truths_agree": float((group["label"] == group["consensus_label"]).mean())}
        model_rows = rows[rows["model"] == rows["model"].iloc[0]]
        out["layers"][layer] = {
            "status": "evaluated", "classes": classes, "models": models,
            "windows_reviewed_eligible": int((model_rows["state"] == "eligible").sum()),
            "windows_consensus_eligible": int((model_rows["consensus_state"] == "eligible").sum()),
            "windows_both": len(both[both["model"] == rows["model"].iloc[0]]),
        }
    return out


def markdown(result: dict) -> str:
    lines = ["# ผลหลักบนผู้พูดชุดตรวจ: ป้ายที่ A1 ยืนยัน เทียบ ป้ายรวม A2/A3 (D-082)", "",
             f"คลิป T0 ชุดตรวจ {len(result['clips'])} คลิป · ใช้หน้าต่างเดียวกันทั้งสองความจริง", ""]
    for layer, data in result["layers"].items():
        lines += [f"## {layer}", ""]
        if data["status"] != "evaluated":
            lines += [data["status"], ""]
            continue
        counts = (f"หน้าต่างที่ใช้ได้: ตามป้ายที่ยืนยัน {data['windows_reviewed_eligible']} · ตามป้ายรวม "
                  f"{data['windows_consensus_eligible']} · ทั้งสองแบบ {data['windows_both']}")
        lines += [counts, "",
                  "| โมเดล | หน้าต่าง | macro-F1 (ยืนยัน) | macro-F1 (ป้ายรวม) | κ (ยืนยัน) | κ (ป้ายรวม) | ความจริงตรงกัน |",
                  "|---|---|---|---|---|---|---|"]
        for model, item in data["models"].items():
            a, b = item["reviewed_truth"], item["consensus_truth"]
            lines.append(f"| {model} | {a['windows']} | {a['macro_f1']:.3f} | {b['macro_f1']:.3f} | "
                         f"{a['cohen_kappa']:.3f} | {b['cohen_kappa']:.3f} | {item['truths_agree']:.3f} |")
        if data["models"]:
            first = next(iter(data["models"].values()))
            lines += ["", "หน้าต่างต่อคลาส (ป้ายที่ยืนยัน / ป้ายรวม): " + " · ".join(
                f"{label} {first['reviewed_truth']['support'][label]}/{first['consensus_truth']['support'][label]}"
                for label in data["classes"]) + " · คลาสที่ไม่มีหน้าต่างได้ F1 เป็น 0 จึงอย่าเทียบ macro-F1 นี้กับผลหลักตรง ๆ"]
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True, help="research.field_audit output folder")
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args(argv)
    targets = [args.predictions.parent / name for name in ("audit_cohort.md", "audit_cohort.json")]
    if any(path.exists() for path in targets):
        raise SystemExit("audit_cohort output already exists beside this run")
    report = json.loads((args.audit / "report.json").read_text(encoding="utf-8"))
    if report.get("status") != "ครบ":
        raise SystemExit("the audit consensus is incomplete (practice only); finish field_audit first")
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    result = build(pd.read_csv(args.predictions), load_records([args.audit / "consensus.jsonl"]), config,
                   clip_keys(args.audit / "manifest.csv"))
    targets[0].write_text(markdown(result), encoding="utf-8")
    # kappa is NaN on windows of a single class: write null, never the invalid JSON token NaN
    targets[1].write_text(json.dumps(plain(result), ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    print(f"audit cohort -> {targets[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
