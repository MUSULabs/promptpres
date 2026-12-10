"""Build a frozen proposer, write draft spans for review, and audit reviewed labels (D-076).

    python -m research.autolabel build   --name v1 --gold consensus.jsonl --gold-manifest pilot_v2.csv
                                         --gold-features <sc02 features> --field-root <field_reading> --speaker-map id_map.csv --out <dir>
    python -m research.autolabel propose --proposer <dir> --sc02-manifest sc02_set_v1.csv --sc02-features <dir> --speaker-map id_map.csv --out drafts.jsonl
    python -m research.autolabel propose --proposer <dir> --field-root <field_reading> --speakers N01 N02 --speaker-map id_map.csv --out drafts.jsonl
    python -m research.autolabel audit   --reviews r.jsonl --drafts d.jsonl --gold consensus.jsonl --manual <V> --out audit.md
"""
from __future__ import annotations

import argparse
import json
import subprocess
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sklearn.metrics import (
    cohen_kappa_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)

from research.agreement_report import LAYERS
from research.features.provenance import sha256_file
from research.model.d071 import _review_spans
from research.model.speakers import load_speaker_map
from research.model.windows import read_features, read_manifest
from research.validate_labels import load_records

from . import core

CONFIG = Path(__file__).resolve().parents[1] / "model" / "experiment-v1.yaml"
DRAFT_FORMAT = "promptpres-auto-draft-v1"
REPO = Path(__file__).resolve().parents[2]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _commit() -> str:
    """Short commit of the code that ran, with "-dirty" when research/ had uncommitted changes."""
    try:
        head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
        changes = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--", "research"],
                                 capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return head + "-dirty" if changes else head


def _links(path: Path) -> dict[str, str]:
    """Speaker-map rows that join two IDs of one person (rows that map an ID to itself change nothing)."""
    return {source: key for source, key in sorted(load_speaker_map(path).items()) if source != key}


def _new_dir(path: Path) -> Path:
    if path.exists():
        raise SystemExit(f"{path} already exists; a proposer version is never overwritten")
    path.mkdir(parents=True)
    return path


def _new_file(path: Path) -> Path:
    if path.exists():
        raise SystemExit(f"{path} already exists; drafts are never overwritten")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


# ---------------------------------------------------------------- build

def _evaluate(table: pd.DataFrame, gold_clips: list, layer: str, config: dict) -> tuple[list[dict], pd.DataFrame]:
    gold_keys = {clip.key for clip in gold_clips}
    target = table[table["clip"].isin(gold_keys)]
    windows = core.predict_without_speaker(table, target, layer, config)
    rows = []
    for clip in gold_clips:
        part = windows[windows["clip"] == clip.key]
        probs, labels = core.bin_probs(part, clip.duration)
        for span in core.spans_for(probs, labels, clip.duration):
            for b in range(int(span["start_s"] / core.BIN_S), int(np.ceil(span["end_s"] / core.BIN_S - 1e-9))):
                truth = core.gold_label_at(clip.spans[layer], (b + 0.5) * core.BIN_S)
                if truth is None:
                    continue
                rows.append({"clip": clip.key, "speaker": clip.speaker, "bin": b, "truth": truth,
                             "predicted": span["label"], "confidence": span["confidence"],
                             "rare": span["label"] in core.ALWAYS_CHECK[layer],
                             "correct": truth == span["label"]})
    return rows, windows


def _layer_metrics(rows: list[dict], threshold: float, classes: list[str]) -> dict:
    frame = pd.DataFrame(rows)
    flagged = (frame["confidence"] < threshold) | frame["rare"]
    precision, recall, f1, support = precision_recall_fscore_support(
        frame["truth"], frame["predicted"], labels=classes, zero_division=0)
    return {
        "bins": len(frame), "accuracy": float(frame["correct"].mean()),
        "macro_f1": float(f1_score(frame["truth"], frame["predicted"], labels=classes, average="macro", zero_division=0)),
        "kappa": float(cohen_kappa_score(frame["truth"], frame["predicted"])),
        "threshold": threshold, "flagged_fraction": float(flagged.mean()),
        "unflagged_accuracy": float(frame.loc[~flagged, "correct"].mean()) if (~flagged).any() else None,
        "flagged_accuracy": float(frame.loc[flagged, "correct"].mean()) if flagged.any() else None,
        "per_class": {c: {"precision": float(p), "recall": float(r), "f1": float(f), "bins": int(s)}
                      for c, p, r, f, s in zip(classes, precision, recall, f1, support)},
        "confusion": {"labels": classes,
                      "matrix": confusion_matrix(frame["truth"], frame["predicted"], labels=classes).tolist()},
    }


def build(args) -> int:
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    mapping = _links(args.speaker_map)
    gold = core.gold_clips(args.gold, args.gold_manifest, args.gold_features)
    if not gold:
        raise SystemExit("no GOLD clips found for calibration")
    clips = gold + core.cue_clips(args.field_root)
    if args.reviews:
        reviewed = core.reviewed_clips(args.reviews, args.drafts, args.review_manifest, args.review_features or
                                       args.gold_features, args.manual)
        # Calibration clips stay human-only: an owner review of a pilot clip is an anchoring check, not training data.
        if both := sorted({c.key for c in reviewed} & {c.key for c in gold}):
            raise SystemExit(f"reviewed clips are also calibration clips: {', '.join(both)}")
        clips += reviewed
    out = _new_dir(args.out)
    proposer = {"name": args.name, "created_at": _now(), "code_commit": _commit(), "model": core.MODEL,
                "speaker_links": mapping,
                "params": core.PARAMS, "bin_s": core.BIN_S, "min_span_s": core.MIN_SPAN_S,
                "target_unflagged_accuracy": core.TARGET_ACCURACY, "always_check": {k: sorted(v) for k, v in
                                                                                   core.ALWAYS_CHECK.items()},
                "clips": {src: sum(c.label_source == src for c in clips) for src in {c.label_source for c in clips}},
                "speakers": len({mapping.get(c.speaker, c.speaker) for c in clips}),
                "inputs": {str(p): sha256_file(p) for p in [*args.gold, args.gold_manifest, args.speaker_map,
                                                             *(args.reviews or []), *(args.drafts or [])]},
                "config_sha256": sha256_file(args.config), "layers": {}}
    report = [f"# ตัวเสนอป้าย {args.name}", "",
              (f"สร้าง {proposer['created_at']} · โค้ด `{proposer['code_commit']}` · คลิปฝึก {proposer['clips']} · "
               f"ผู้พูด {proposer['speakers']} คน · รหัสที่เชื่อมเป็นคนเดียวกัน {len(mapping)} คู่"), "",
              ("วัดแบบไม่เห็นผู้พูดเป้าหมาย (leave-one-speaker-out) เทียบกับป้ายสรุปกลางของคน 3 คนบน 15 คลิปนำร่อง "
               "ทุก 0.5 วินาที ช่วงที่ป้ายสรุปกำกวมไม่นับ"), "",
              ("ความกว้างหน้าต่างและค่าความมั่นใจขั้นต่ำเลือกจากชุดเดียวกับที่ใช้วัด ตัวเลขในรายงานนี้จึงอาจดีกว่าจริงเล็กน้อย "
               "ค่าที่ใช้รายงานในเล่มคือผลชุดตรวจ (audit) หลังเจ้าของตรวจป้าย"), ""]
    for layer in LAYERS:
        classes = list(LAYERS[layer])
        best = None
        for width in args.widths:
            table = core.window_table(clips, layer, width, config, mapping)
            rows, _ = _evaluate(table, gold, layer, config)
            score = f1_score([r["truth"] for r in rows], [r["predicted"] for r in rows], labels=classes,
                             average="macro", zero_division=0)
            if best is None or score > best[0]:
                best = (score, width, table, rows)
        _, width, table, rows = best
        threshold = core.calibrate(rows)
        metrics = _layer_metrics(rows, threshold, classes)
        path = out / f"training_{layer}.parquet"
        table.to_parquet(path, index=False)
        proposer["layers"][layer] = {"width_s": width, "threshold": threshold, "training_rows": int((table["state"] == "eligible").sum()),
                                     "training_sha256": sha256_file(path), "loso": metrics}
        pd.DataFrame(rows).to_csv(out / f"loso_{layer}.csv", index=False)
        report += [f"## {layer} (หน้าต่าง {width:g} วินาที)", "",
                   f"- ตรงกับคน {metrics['accuracy']:.1%} · macro-F1 {metrics['macro_f1']:.2f} · κ {metrics['kappa']:.2f}",
                   (f"- ค่าความมั่นใจขั้นต่ำ {threshold:.2f}: เวลาที่ต้องเปิดตรวจ {metrics['flagged_fraction']:.0%} · "
                    f"ส่วนที่ไม่ติดธงตรงกับคน {(metrics['unflagged_accuracy'] or 0):.1%} · "
                    f"ส่วนที่ติดธงตรงกับคน {(metrics['flagged_accuracy'] or 0):.1%}"), "",
                   "| คลาส | precision | recall | F1 | จำนวน bin |", "|---|---|---|---|---|"]
        report += [f"| {c} | {v['precision']:.2f} | {v['recall']:.2f} | {v['f1']:.2f} | {v['bins']} |"
                   for c, v in metrics["per_class"].items()]
        report += ["", "ตาราง confusion (แถว = คน, คอลัมน์ = ตัวเสนอ)", "",
                   "| | " + " | ".join(classes) + " |", "|---" * (len(classes) + 1) + "|"]
        report += [f"| {c} | " + " | ".join(str(v) for v in row) + " |"
                   for c, row in zip(classes, metrics["confusion"]["matrix"])]
        report.append("")
    (out / "proposer.json").write_text(json.dumps(proposer, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "proposer_report.md").write_text("\n".join(report), encoding="utf-8")
    print(f"proposer {args.name} -> {out}")
    return 0


# ---------------------------------------------------------------- propose

def _targets(args) -> list:
    clips = []
    if args.sc02_manifest:
        for blind, row in read_manifest(args.sc02_manifest).items():
            if args.clips and blind not in args.clips:
                continue
            frames, _ = read_features(row["source_clip_id"], args.sc02_features)
            clips.append(core.target_clip(blind, row["participant_id"], row["source_offset_s"],
                                          row["masked_media_duration_s"], frames))
    if args.field_root:
        packets = core.field_packets(args.field_root)
        for speaker in args.speakers:
            packet = packets[speaker]
            for row in core.register_rows(packet):
                if row["take"] == args.take and (not args.clips or row["clip_id"] in args.clips):
                    frames, _ = read_features(row["clip_id"], packet / "features")
                    clips.append(core.target_clip(row["clip_id"], speaker, 0.0, float(row["duration_s"]), frames))
    if not clips:
        raise SystemExit("no target clips")
    return clips


def propose(args) -> int:
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    proposer = json.loads((args.proposer / "proposer.json").read_text(encoding="utf-8"))
    mapping = _links(args.speaker_map)
    if mapping != proposer.get("speaker_links"):
        # Leave-one-speaker-out is only true if the training rows grouped people the same way as the targets.
        raise SystemExit("the speaker map links different IDs than when this proposer was built; build it again")
    proposer_sha = sha256_file(args.proposer / "proposer.json")
    targets = _targets(args)
    out = _new_file(args.out)
    created, records, summary = _now(), [], defaultdict(lambda: defaultdict(float))
    for layer in LAYERS:
        spec = proposer["layers"][layer]
        train_path = args.proposer / f"training_{layer}.parquet"
        if sha256_file(train_path) != spec["training_sha256"]:
            raise SystemExit(f"{train_path} changed after the proposer was frozen")
        train = pd.read_parquet(train_path)
        table = core.window_table(targets, layer, spec["width_s"], config, mapping)
        windows = core.predict_without_speaker(train, table, layer, config)
        for clip in targets:
            probs, labels = core.bin_probs(windows[windows["clip"] == clip.key], clip.duration)
            for i, span in enumerate(core.spans_for(probs, labels, clip.duration), 1):
                reason = core.check_reason(layer, span, spec["threshold"])
                records.append({
                    "format": DRAFT_FORMAT, "annotation_id": f"{clip.key}-a{layer[1]}{i:03d}", "clip_id": clip.key,
                    "layer": layer, "start_s": span["start_s"], "end_s": span["end_s"], "draft_label": span["label"],
                    "confidence": round(span["confidence"], 3), "check": reason is not None, "check_reason": reason,
                    "scope": "span", "flags": [], "tier": "DRAFT_AUTO", "label_source": "model_proposed",
                    "verified": False, "proposer_version": proposer["name"], "proposer_sha256": proposer_sha,
                    "created_at": created})
                summary[clip.key]["spans"] += 1
                summary[clip.key]["check_s"] += (span["end_s"] - span["start_s"]) if reason else 0
                summary[clip.key]["seconds"] = clip.duration
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    if args.into_packets:
        # Freeze each speaker's T0 drafts beside the intake packet, where the returns check looks for them.
        packets, speaker_of = core.field_packets(args.field_root), {c.key: c.speaker for c in targets}
        by_speaker = defaultdict(list)
        for r in records:
            by_speaker[speaker_of[r["clip_id"]]].append(r)
        for speaker, rows in by_speaker.items():
            path = _new_file(packets[speaker] / "drafts" / f"{speaker}_auto_draft.jsonl")
            path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    lines = [f"# ป้ายร่างจากตัวเสนอ {proposer['name']}", "", f"{len(targets)} คลิป · {len(records)} ช่วง", "",
             "| คลิป | ความยาว (วินาที) | จำนวนช่วง (มือ+มอง) | เวลาที่ต้องเปิดตรวจ (วินาที) |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['seconds']:.0f} | {v['spans']:.0f} | {v['check_s']:.0f} |" for k, v in sorted(summary.items())]
    out.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(records)} draft spans for {len(targets)} clips -> {out}")
    return 0


# ---------------------------------------------------------------- audit

def _labels_by_bin(spans: list[dict], n_bins: int) -> list[str | None]:
    return [core.gold_label_at(spans, (b + 0.5) * core.BIN_S) for b in range(n_bins)]


def audit(args) -> int:  # noqa: C901, PLR0912 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    drafts = load_records(args.drafts)
    reviews = defaultdict(list)
    for rec in load_records(args.reviews):
        reviews[rec["clip_id"]].append(rec)
    blind_to_clip = {}
    if args.gold_manifest:
        blind_to_clip = {b: r["source_clip_id"] for b, r in read_manifest(args.gold_manifest).items()}
    gold = defaultdict(lambda: defaultdict(list))  # clip -> (layer, rater) -> spans
    for rec in load_records(args.gold):
        if rec.get("layer") not in LAYERS or rec.get("record_role") not in {"consensus", "independent"}:
            continue
        clip = blind_to_clip.get(rec["blind_id"], rec["blind_id"])
        rater = "consensus" if rec["record_role"] == "consensus" else rec["reviewer_id"]
        gold[clip][rec["layer"], rater].append({"start_s": rec["start_s"], "end_s": rec["end_s"],
                                                 "final_label": rec["final_label"], "ambiguous": rec["ambiguous"]})
    pairs = defaultdict(lambda: defaultdict(lambda: ([], [])))  # layer -> comparison -> (a, b)
    for clip, records in sorted(reviews.items()):
        if clip not in gold:
            continue
        duration = max(d["end_s"] for d in drafts if d["clip_id"] == clip)
        n_bins = int(np.ceil(duration / core.BIN_S - 1e-9))
        reviewed = _review_spans(records, drafts, clip, duration, args.manual, kind="auto")
        for layer in LAYERS:
            proposed = [{"start_s": d["start_s"], "end_s": d["end_s"], "final_label": d["draft_label"], "ambiguous": False}
                        for d in drafts if d["clip_id"] == clip and d["layer"] == layer]
            series = {"proposal": _labels_by_bin(proposed, n_bins), "reviewed": _labels_by_bin(reviewed[layer], n_bins)}
            for (gold_layer, rater), spans in gold[clip].items():
                if gold_layer == layer:
                    series[f"human:{rater}"] = _labels_by_bin(spans, n_bins)
            for left, right in [("proposal", "reviewed"), *[(name, other) for name in ("proposal", "reviewed")
                                                             for other in series if other.startswith("human:")]]:
                for x, y in zip(series[left], series[right]):
                    if x is not None and y is not None:
                        pairs[layer][f"{left} vs {right}"][0].append(x)
                        pairs[layer][f"{left} vs {right}"][1].append(y)
    lines = ["# ตรวจคุณภาพป้ายที่ผ่านการยืนยัน", "",
             ("เทียบทุก 0.5 วินาที · `proposal` = ป้ายเสนอก่อนตรวจ · `reviewed` = หลังเจ้าของตรวจ · "
              "`human:*` = ป้ายที่คนติดโดยไม่เห็นป้ายเสนอ"), "",
             "| ชั้น | การเทียบ | bin | ตรงกัน | κ |", "|---|---|---|---|---|"]
    result = {}
    for layer, comparisons in pairs.items():
        for name, (a, b) in sorted(comparisons.items()):
            agree = float(np.mean([x == y for x, y in zip(a, b)]))
            kappa = float(cohen_kappa_score(a, b)) if len(set(a) | set(b)) > 1 else 1.0
            result[f"{layer}:{name}"] = {"bins": len(a), "agreement": agree, "kappa": kappa}
            lines.append(f"| {layer} | {name} | {len(a)} | {agree:.1%} | {kappa:.2f} |")
    out = _new_file(args.out)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"audit -> {out}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--name", required=True)
    b.add_argument("--gold", type=Path, nargs="+", required=True)
    b.add_argument("--gold-manifest", type=Path, required=True)
    b.add_argument("--gold-features", type=Path, required=True)
    b.add_argument("--field-root", type=Path, required=True)
    b.add_argument("--reviews", type=Path, nargs="+")
    b.add_argument("--drafts", type=Path, nargs="+")
    b.add_argument("--review-manifest", type=Path)
    b.add_argument("--review-features", type=Path)
    b.add_argument("--manual")
    b.add_argument("--widths", type=float, nargs="+", default=[1.0, 2.0])
    b.add_argument("--speaker-map", type=Path, required=True,
                   help="source_id,speaker_key; links IDs of one person (e.g. an N speaker who was in SC02)")
    b.add_argument("--config", type=Path, default=CONFIG)
    b.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("propose")
    p.add_argument("--proposer", type=Path, required=True)
    p.add_argument("--sc02-manifest", type=Path)
    p.add_argument("--sc02-features", type=Path)
    p.add_argument("--field-root", type=Path)
    p.add_argument("--speakers", nargs="+", default=[])
    p.add_argument("--take", default="T0")
    p.add_argument("--into-packets", action="store_true",
                   help="also write <speaker>_auto_draft.jsonl into each intake packet's drafts folder (field returns)")
    p.add_argument("--clips", nargs="+", default=[])
    p.add_argument("--speaker-map", type=Path, required=True,
                   help="source_id,speaker_key; links IDs of one person (e.g. an N speaker who was in SC02)")
    p.add_argument("--config", type=Path, default=CONFIG)
    p.add_argument("--out", type=Path, required=True)
    a = sub.add_parser("audit")
    a.add_argument("--reviews", type=Path, nargs="+", required=True)
    a.add_argument("--drafts", type=Path, nargs="+", required=True)
    a.add_argument("--gold", type=Path, nargs="+", required=True)
    a.add_argument("--gold-manifest", type=Path, help="maps masked blind IDs of field returns to clip IDs")
    a.add_argument("--manual", required=True)
    a.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "build":
        if args.reviews and not (args.drafts and args.review_manifest and args.manual):
            parser.error("--reviews needs --drafts, --review-manifest and --manual")
        return build(args)
    if args.command == "propose":
        if bool(args.sc02_manifest) == bool(args.field_root):
            parser.error("choose --sc02-manifest or --field-root")
        if args.sc02_manifest and not args.sc02_features:
            parser.error("--sc02-manifest needs --sc02-features")
        if args.field_root and not args.speakers:
            parser.error("--field-root needs --speakers")
        if args.into_packets and (not args.field_root or args.take != "T0" or args.clips):
            parser.error("--into-packets writes whole T0 sets from --field-root only")
        return propose(args)
    return audit(args)


if __name__ == "__main__":
    raise SystemExit(main())
