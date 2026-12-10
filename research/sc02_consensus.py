"""Build SC02 pilot consensus records from three independent annotators (D-076 step 0).

Every split point of any annotator cuts the timeline, so each piece has one label per annotator:
- all three agree -> consensus_basis "agreed"
- two of three agree -> the majority label, "adjudicated" by the owner-approved majority rule
- no majority -> "adjudicated" and ambiguous, so the experiment excludes that time
Two or more supporters marking a piece ambiguous also makes it ambiguous.
No label is invented here: every consensus label is a label at least two annotators gave.

    python -m research.sc02_consensus --labels independent.jsonl --manifest pilot_v2.csv --out <private dir>
"""
from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

from research.private_output import new_private_output
from research.validate_labels import (
    EDGE_TOL_S,
    PRIMARY_LAYERS,
    load_manifest,
    load_records,
    validate,
)

ADJUDICATOR = "A1"
RULE_NOTE = "majority of 3 independent annotators (D-076)"
MIN_PIECE_S = 1e-6


def _label_at(spans: list[dict], t: float) -> dict | None:
    for span in spans:
        if span["start_s"] <= t < span["end_s"]:
            return span
    return None


def consensus_for(records: list[dict], blind: str, layer: str, duration: float, created_at: str, *,  # noqa: C901, PLR0912 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
                  reviewer_id: str = ADJUDICATOR, adjudicator_id: str | None = ADJUDICATOR,
                  rule_note: str = RULE_NOTE, ambiguous_if: str = "two") -> list[dict]:
    """Consensus pieces of one clip and layer.

    ambiguous_if: "two" (pilot, three raters) marks a piece ambiguous when two supporters say so; "any" (D-082
    audit pair) when any rater does. With two raters a disagreement has no majority, so it is ambiguous either way.
    adjudicator_id is written on rule-decided pieces; the schema needs one. D-082 passes "A0", the code for "the
    rule, not a person" (research.field_audit.RULE_CODE), because the owner is the person being measured.
    """
    if ambiguous_if not in ("two", "any"):
        raise ValueError("ambiguous_if must be 'two' or 'any'")
    by_reviewer = defaultdict(list)
    for rec in records:
        if rec["blind_id"] == blind and rec["layer"] == layer and rec["record_role"] == "independent":
            by_reviewer[rec["reviewer_id"]].append(rec)
    if len(by_reviewer) < 2:
        raise ValueError(f"{blind} {layer}: needs at least two independent annotators")
    for spans in by_reviewer.values():
        spans.sort(key=lambda r: r["start_s"])
    cuts = {0.0, duration}
    for spans in by_reviewer.values():
        for span in spans:
            cuts.update(t for t in (span["start_s"], span["end_s"]) if 0 < t < duration)
    cuts = sorted(cuts)

    pieces = []
    for start, end in itertools.pairwise(cuts):
        if end - start < MIN_PIECE_S:
            continue
        middle = (start + end) / 2
        found = {rid: _label_at(spans, middle) for rid, spans in by_reviewer.items()}
        given = {rid: rec for rid, rec in found.items() if rec is not None}
        if len(given) < 2:
            raise ValueError(f"{blind} {layer}: fewer than two annotators label {start:.3f}-{end:.3f}")
        votes = Counter(rec["final_label"] for rec in given.values())
        label, count = min(votes.items(), key=lambda kv: (-kv[1], kv[0]))
        supporters = [rec for rec in given.values() if rec["final_label"] == label]
        majority = count * 2 > len(given)
        flagged = given.values() if ambiguous_if == "any" else supporters
        ambiguous = not majority or sum(rec["ambiguous"] for rec in flagged) >= (1 if ambiguous_if == "any" else 2)
        basis = "agreed" if count == len(given) and len(given) >= 2 else "adjudicated"
        sources = tuple(sorted(rec["annotation_id"] for rec in given.values()))
        pieces.append({"start_s": start, "end_s": end, "label": label, "ambiguous": ambiguous,
                       "basis": basis, "sources": sources})

    merged = []
    for piece in pieces:
        last = merged[-1] if merged else None
        same = last and all(last[k] == piece[k] for k in ("label", "ambiguous", "basis", "sources"))
        if same and abs(last["end_s"] - piece["start_s"]) < 1e-9:
            last["end_s"] = piece["end_s"]
        else:
            merged.append(dict(piece))

    out = []
    for i, piece in enumerate(merged, 1):
        agreed = piece["basis"] == "agreed"
        out.append({
            "annotation_id": f"{blind}-C-{layer[:2]}{i:03d}", "blind_id": blind, "tier": "GOLD_MANUAL",
            "record_role": "consensus", "label_source": "manual", "reviewer_id": reviewer_id,
            "adjudicator_id": None if agreed else adjudicator_id, "consensus_basis": piece["basis"],
            "source_annotation_ids": list(piece["sources"]), "manual_version": records[0]["manual_version"],
            "created_at": created_at, "layer": layer, "start_s": round(piece["start_s"], 3),
            "end_s": round(piece["end_s"], 3), "final_label": piece["label"], "ambiguous": piece["ambiguous"],
            "evidence_note": None if agreed else rule_note,
        })
    if out and (out[0]["start_s"] > EDGE_TOL_S or duration - out[-1]["end_s"] > EDGE_TOL_S):
        raise ValueError(f"{blind} {layer}: consensus does not cover the clip")
    return out


def build(records: list[dict], manifest: dict) -> list[dict]:
    versions = {r["manual_version"] for r in records}
    if len(versions) != 1:
        raise ValueError("independent records must share one manual version")
    created = datetime.now(UTC).isoformat(timespec="seconds")
    out = []
    for blind in sorted({r["blind_id"] for r in records}):
        duration = manifest[blind]["masked_media_duration_s"]
        for layer in PRIMARY_LAYERS:
            out += consensus_for(records, blind, layer, duration, created)
    return out


def summary(consensus: list[dict]) -> str:
    seconds = defaultdict(float)
    for rec in consensus:
        state = "ambiguous" if rec["ambiguous"] else rec["consensus_basis"]
        seconds[rec["layer"], state] += rec["end_s"] - rec["start_s"]
    lines = ["# SC02 pilot consensus", "", "| layer | agreed s | majority s | ambiguous s |", "|---|---|---|---|"]
    for layer in PRIMARY_LAYERS:
        lines.append(f"| {layer} | {seconds[layer, 'agreed']:.1f} | {seconds[layer, 'adjudicated']:.1f} "
                     f"| {seconds[layer, 'ambiguous']:.1f} |")
    by_label = defaultdict(float)
    for rec in consensus:
        if not rec["ambiguous"]:
            by_label[rec["layer"], rec["final_label"]] += rec["end_s"] - rec["start_s"]
    lines += ["", "| layer | label | seconds |", "|---|---|---|"]
    lines += [f"| {layer} | {label} | {s:.1f} |" for (layer, label), s in sorted(by_label.items())]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--labels", type=Path, nargs="+", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    out = new_private_output(args.out, "sc02_final")
    records = [r for r in load_records(args.labels) if r.get("record_role") == "independent"]
    manifest = load_manifest(args.manifest)
    consensus = build(records, manifest)
    problems = validate(records + consensus, manifest)
    if problems:
        raise SystemExit(f"consensus failed validation: {problems[0]}")
    out.mkdir(parents=True)
    (out / "consensus.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in consensus),
                                         encoding="utf-8")
    (out / "coverage.md").write_text(summary(consensus), encoding="utf-8")
    print(f"{len(consensus)} consensus records -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
