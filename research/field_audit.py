"""D-082 audit of the reviewed T0 labels: A2/A3 consensus and the comparisons the protocol promises.

On every fifth speaker (N03, N08, N13) A2 and A3 label the T0 take blind, without the proposer's drafts, while the
owner (A1) reviews the drafts of the same take. This tool:

1. builds a two-rater consensus of A2 and A3 per T0 clip and layer (sc02_consensus with the D-082 rule):
   both agree -> that label; they disagree, or either marks the time ambiguous -> ambiguous (excluded from
   scoring). No one picks a label: the owner is the person being measured, so there is no third adjudicator.
   Disagreements are written as "adjudicated" by rule, ambiguous, with the rule in evidence_note; reviewer and
   adjudicator code A0 means "the rule, not a person" (the schema needs a code there).
2. compares, on 0.5 s bins (agreement_report rules), per layer, overall and per speaker:
   A2 vs A3 (the human ceiling), owner-reviewed vs A2 / A3 / consensus (how good the reviewed labels are), and
   proposal vs consensus / owner-reviewed (how far review followed the proposal: anchoring).
   Primary bin set: ambiguous bins left out; "all bins" is shown beside it for the comparisons between people
   only, because an ambiguous consensus piece has no real label to compare against.

    python -m research.field_audit --field-root <D071/field_reading> --out <D071/audit/v1> [--speakers N03 N08 N13]

It reads each speaker's workflow/results (independent.jsonl, auto_reviewed.jsonl, auto_drafts.jsonl,
manifest_PRIVATE.csv). It stops if any audit speaker lacks a returned label set; --allow-partial makes a practice
report from what is there, marked "ยังไม่ครบ". Output (private, never in git): consensus.jsonl, manifest.csv,
report.json, report.md. The consensus records are GOLD consensus built from GOLD independent records; they are
reported beside the main result and never used for training.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from research import agreement_report as agreement
from research import field_workflow as workflow
from research.model.d071 import _review_spans
from research.private_output import new_private_output
from research.sc02_consensus import consensus_for
from research.validate_labels import PRIMARY_LAYERS, validate

RAW = ("A2", "A3")
RULE = "D-082: A2 and A3 disagree or one marked ambiguous; ambiguous by rule, no label chosen"
RULE_CODE = "A0"  # written as reviewer/adjudicator of consensus pieces: the rule decided, not a person
COMPARISONS = (("A2", "A3"), ("reviewed", "A2"), ("reviewed", "A3"), ("reviewed", "consensus"),
               ("proposal", "consensus"), ("proposal", "reviewed"))
NAMES = {"A2": "A2", "A3": "A3", "consensus": "ป้ายรวม A2/A3", "reviewed": "ป้ายที่ A1 ยืนยัน",
         "proposal": "ป้ายเสนอ"}
BIN_SETS = (("ambiguous_excluded", True), ("all_bins", False))


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def speaker_inputs(packet: Path) -> dict:
    """T0 clips of one speaker with A2/A3 independent records, the owner's review and the proposals."""
    results = packet / "workflow" / "results"
    rows = {}
    if (results / "manifest_PRIVATE.csv").exists():
        rows = {row["blind_id"]: row for row in workflow.read_csv(results / "manifest_PRIVATE.csv")
                if "_T0_" in row["source_clip_id"]}
    independent = [rec for rec in read_jsonl(results / "independent.jsonl")
                   if rec.get("blind_id") in rows and rec.get("reviewer_id") in RAW
                   and rec.get("tier") == "GOLD_MANUAL" and rec.get("record_role") == "independent"
                   and rec.get("layer") in PRIMARY_LAYERS]
    reviews, drafts = read_jsonl(results / "auto_reviewed.jsonl"), read_jsonl(results / "auto_drafts.jsonl")
    clips, missing = {}, []
    for blind, row in sorted(rows.items()):
        source, duration = row["source_clip_id"], float(row["masked_media_duration_s"])
        have = {rec["reviewer_id"] for rec in independent if rec["blind_id"] == blind}
        missing += [f"{source} ไม่มีป้ายของ {who}" for who in RAW if who not in have]
        mine = [rec for rec in reviews if rec.get("clip_id") == source]
        if not mine:
            missing.append(f"{source} ไม่มีผลตรวจป้ายร่างของ A1")
        clips[blind] = {"source": source, "duration": duration, "row": row, "reviews": mine,
                        "drafts": [d for d in drafts if d.get("clip_id") == source]}
    if not rows:
        missing.append("ยังไม่มีผลที่รับคืนของเทก T0")
    return {"clips": clips, "independent": independent, "missing": missing}


def as_spans(items: list[dict], ambiguous_key: str | None = "ambiguous") -> list[agreement.Span]:
    return sorted(agreement.Span(float(s["start_s"]), float(s["end_s"]), s["final_label"],
                                 bool(s.get(ambiguous_key)) if ambiguous_key else False) for s in items)


def pair_result(spans: dict, clips: dict, layer: str, a: str, b: str, drop: bool) -> dict | None:
    if not any((blind, a) in spans for blind in clips) or not any((blind, b) in spans for blind in clips):
        return None
    table = agreement.bin_table(spans, [a, b], clips, layer)
    pair = agreement.layer_agreement(table, agreement.LAYERS[layer], drop_ambiguous=drop)["pairs"][0]
    matrix = pair["confusion"]
    per_class = {}
    for i, label in enumerate(agreement.LAYERS[layer]):
        total = matrix[i, :].sum() + matrix[:, i].sum()
        per_class[label] = float(2 * matrix[i, i] / total) if total else math.nan
    return {"n_bins": pair["n_bins"], "cohen_kappa": float(pair["cohen_kappa"]),
            "percent_agreement": float(pair["percent_agreement"]), "class_f1": per_class,
            "confusion": matrix.tolist()}


def build(field_root: Path, speakers: list[str], *, allow_partial: bool = False) -> dict:  # noqa: C901, PLR0912 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    packets = workflow.current_packets(field_root)
    unknown = [speaker for speaker in speakers if speaker not in packets]
    if unknown:
        raise ValueError(f"ไม่พบงานของ {', '.join(unknown)}")
    created = datetime.now(UTC).isoformat(timespec="seconds")
    spans, clips, consensus, independent, manifest_rows, missing, by_speaker = {}, {}, [], [], [], [], {}
    for speaker in speakers:
        found = speaker_inputs(packets[speaker])
        missing += [f"{speaker}: {text}" for text in found["missing"]]
        for blind, clip in found["clips"].items():
            own = [rec for rec in found["independent"] if rec["blind_id"] == blind]
            raters = {rec["reviewer_id"] for rec in own}
            if raters != set(RAW) or not clip["reviews"]:
                continue  # incomplete clip: only allowed in a practice run, and then left out
            clips[blind] = agreement.Clip(clip["duration"], speaker, False, PRIMARY_LAYERS)
            by_speaker.setdefault(speaker, []).append(blind)
            manifest_rows.append(clip["row"])
            independent += own
            reviewed = _review_spans(clip["reviews"], clip["drafts"], clip["source"], clip["duration"],
                                     clip["reviews"][0]["manual_version"], kind="auto")
            for layer in PRIMARY_LAYERS:
                pieces = consensus_for(own, blind, layer, clip["duration"], created, reviewer_id=RULE_CODE,
                                       adjudicator_id=RULE_CODE, rule_note=RULE, ambiguous_if="any")
                consensus += pieces
                for who in RAW:
                    spans.setdefault(layer, {})[(blind, who)] = as_spans(
                        [rec for rec in own if rec["layer"] == layer and rec["reviewer_id"] == who])
                spans[layer][(blind, "consensus")] = as_spans(pieces)
                spans[layer][(blind, "reviewed")] = as_spans(reviewed[layer])
                spans[layer][(blind, "proposal")] = as_spans(
                    [d | {"final_label": d["draft_label"]} for d in clip["drafts"] if d["layer"] == layer], None)
    if missing and not allow_partial:
        raise ValueError("ผลชุดตรวจยังไม่ครบ: " + "; ".join(missing))
    if not clips:
        raise ValueError("ยังไม่มีเทก T0 ของชุดตรวจที่มีป้ายครบทั้ง A2 A3 และ A1")
    manifest = {row["blind_id"]: {"masked_media_duration_s": float(row["masked_media_duration_s"]),
                                  "source_offset_s": float(row["source_offset_s"]),
                                  "source_end_s": float(row["source_end_s"])} for row in manifest_rows}
    problems = validate(independent + consensus, manifest)
    if problems:
        raise ValueError(f"ป้ายรวมไม่ผ่านการตรวจ: {problems[0]}")
    report = {"status": "ยังไม่ครบ (ใช้ซ้อมเท่านั้น)" if missing else "ครบ", "missing": missing,
              "speakers": sorted(by_speaker), "clips": len(clips), "rule": RULE, "created_at": created, "layers": {}}
    for layer in PRIMARY_LAYERS:
        layer_out = {}
        for bin_set, drop in BIN_SETS:
            groups = {"all": clips} | {sp: {b: clips[b] for b in blinds} for sp, blinds in sorted(by_speaker.items())}
            layer_out[bin_set] = {
                f"{a}~{b}": {group: pair_result(spans[layer], subset, layer, a, b, drop)
                             for group, subset in groups.items()}
                for a, b in COMPARISONS if drop or "consensus" not in (a, b)}
        seconds = {"agreed": 0.0, "ambiguous": 0.0}
        for rec in consensus:
            if rec["layer"] == layer:
                seconds["ambiguous" if rec["ambiguous"] else "agreed"] += rec["end_s"] - rec["start_s"]
        layer_out["consensus_seconds"] = {key: round(value, 1) for key, value in seconds.items()}
        report["layers"][layer] = layer_out
    return {"report": report, "consensus": consensus, "manifest": manifest_rows}


def plain(value):
    """JSON-safe copy: NaN (an empty or one-class set) becomes null, arrays become lists."""
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, np.ndarray):
        return plain(value.tolist())
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def fmt(value) -> str:
    return "—" if value is None or (isinstance(value, float) and math.isnan(value)) else f"{value:.3f}"


def markdown(report: dict) -> str:
    lines = [f"# ชุดตรวจ D-082 · สถานะ: {report['status']}", "",
             f"ผู้พูด {', '.join(report['speakers'])} · เทก T0 {report['clips']} คลิป · ช่วงละ 0.5 วินาที",
             f"กติกาป้ายรวม: {report['rule']}", ""]
    if report["missing"]:
        lines += ["ยังขาด:", *[f"- {item}" for item in report["missing"]], ""]
    for layer, data in report["layers"].items():
        seconds = data["consensus_seconds"]
        lines += [f"## {layer}", "", f"ป้ายรวม: ตรงกัน {seconds['agreed']} วินาที · กำกวม {seconds['ambiguous']} วินาที", ""]
        for bin_set, _ in BIN_SETS:
            title = "ไม่นับช่วงกำกวม (ผลหลัก)" if bin_set == "ambiguous_excluded" else "นับทุกช่วง (เทียบ)"
            lines += [f"### {title}", "", "| เทียบ | กลุ่ม | ช่วง | κ | ตรงกัน |", "|---|---|---|---|---|"]
            for key, groups in data[bin_set].items():
                a, b = key.split("~")
                for group, result in groups.items():
                    if result:
                        lines.append(f"| {NAMES[a]} กับ {NAMES[b]} | {group} | {result['n_bins']} | "
                                     f"{fmt(result['cohen_kappa'])} | {fmt(result['percent_agreement'])} |")
            lines.append("")
    lines += ["ป้ายรวมใช้รายงานคู่กับผลหลักเท่านั้น ไม่ใช้ฝึกโมเดล", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--field-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--speakers", nargs="+")
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args(argv)
    speakers = args.speakers or [sp for sp in workflow.current_packets(args.field_root) if workflow.is_audit_speaker(sp)]
    out = new_private_output(args.out, "audit")
    result = build(args.field_root, speakers, allow_partial=args.allow_partial)
    out.mkdir(parents=True)
    (out / "consensus.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in result["consensus"]),
                                         encoding="utf-8")
    with (out / "manifest.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, workflow.MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(result["manifest"])
    (out / "report.json").write_text(json.dumps(plain(result["report"]), ensure_ascii=False, indent=1, allow_nan=False,
                                                default=str), encoding="utf-8")
    (out / "report.md").write_text(markdown(result["report"]), encoding="utf-8")
    print(f"{result['report']['status']} · {result['report']['clips']} คลิป -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
