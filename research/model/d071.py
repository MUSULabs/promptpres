"""Load the locked field cohort and screened SC02 supplement for the visual experiment."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path

from research.agreement_report import LAYERS
from research.collector_intake import LAYERS as CUE_LAYERS
from research.collector_intake import read_register
from research.validate_labels import EDGE_TOL_S, load_records

from .speakers import field_speech_mode, field_take
from .windows import (
    Clip,
    _validated_consensus,
    gold_spans,
    landmark_models,
    read_features,
    read_manifest,
)

# Two kinds of drafts reach the experiment only through one complete human review (D-071, D-076):
# scenario cues of scripted takes, and the frozen local auto-labeller's proposals (T0 and SC02).
REVIEW_KINDS = {
    "cue": {"format": "promptpres-cue-review-v1", "tier": "CUE_REVIEWED", "source": "cue_derived"},
    "auto": {"format": "promptpres-auto-review-v1", "tier": "AUTO_REVIEWED", "source": "model_proposed"},
}


def review_kind(record: dict) -> str | None:
    return next((kind for kind, spec in REVIEW_KINDS.items() if record.get("format") == spec["format"]), None)


def _review_spans(reviews, drafts, clip_id, duration, manual, kind="cue"):  # noqa: C901, PLR0912 (one check per provenance rule, in the order the protocol lists them)
    spec = REVIEW_KINDS[kind]
    expected = {d["annotation_id"]: d for d in drafts if d["clip_id"] == clip_id}
    if not expected or not reviews or len({r.get("reviewer_id") for r in reviews}) != 1:
        raise ValueError(f"{clip_id}: supply one complete human {kind} review")
    used, annotations = set(), set()
    spans = {layer: [] for layer in LAYERS}
    for r in reviews:
        aid, action, layer = r.get("annotation_id"), r.get("review_action"), r.get("layer")
        if (r.get("format") != spec["format"] or r.get("tier") != spec["tier"]
                or r.get("verified") is not True or r.get("manual_version") != manual
                or r.get("reviewer_id") not in {"A1", "A2", "A3"} or not aid or aid in annotations
                or not r.get("reviewed_at") or layer not in CUE_LAYERS
                or action not in {"accepted", "modified", "added", "rejected"}):
            raise ValueError(f"{clip_id}: invalid or unversioned human cue review")
        annotations.add(aid)
        sid, original = r.get("source_annotation_id"), r.get("original_draft")
        if action == "added":
            if sid is not None or original is not None or r.get("label_source") != "manual":
                raise ValueError(f"{clip_id}: added span has a cue source")
        else:
            if (sid not in expected or sid in used or original != expected[sid]
                    or original["layer"] != layer or r.get("label_source") != spec["source"]):
                raise ValueError(f"{clip_id}: review does not match intake draft")
            used.add(sid)
        if action != "accepted" and not str(r.get("reason") or "").strip():
            raise ValueError(f"{clip_id}: review action requires a reason")
        start, end, label = r.get("start_s"), r.get("end_s"), r.get("final_label")
        if action == "rejected":
            if (start, end, label) != (None, None, None):
                raise ValueError(f"{clip_id}: rejected cue carries a label")
            continue
        allowed = LAYERS[layer] if layer in LAYERS else CUE_LAYERS[layer][1]
        if (label not in allowed or not all(type(t) in (int, float) and math.isfinite(t) for t in (start, end))
                or not 0 <= start < end <= duration + 0.001):
            raise ValueError(f"{clip_id}: invalid reviewed span")
        if action == "accepted" and (original["scope"] != "span" or
                (start, end, label) != (original["start_s"], original["end_s"], original["draft_label"])
                or ("holding_notes" in r["final_flags"]) != ("holding_notes" in original["flags"])):
            raise ValueError(f"{clip_id}: accepted cue changed or has no exact boundary")
        if layer in spans:
            # A reviewer who cannot decide marks the span ambiguous; the experiment then excludes it.
            spans[layer].append({"start_s": start, "end_s": end, "final_label": label,
                                 "ambiguous": r.get("ambiguous") is True})
    if used != set(expected):
        raise ValueError(f"{clip_id}: unreviewed intake cues")
    for items in spans.values():
        items.sort(key=lambda s: s["start_s"])
        if any(a["end_s"] > b["start_s"] for a, b in pairwise(items)):
            raise ValueError(f"{clip_id}: overlapping reviewed spans")
    return spans


def _action_summary(by_clip: dict) -> dict:
    counts = Counter(r["review_action"] for records in by_clip.values() for r in records if r["layer"] in LAYERS)
    originals = counts["accepted"] + counts["modified"] + counts["rejected"]
    return {"clips": len(by_clip), "visual_cues": originals, "actions": dict(counts),
            "changed_or_rejected_fraction": (counts["modified"] + counts["rejected"]) / originals if originals else None}


def load_d071(manifest_path: Path, labels, features: Path, config, *, register_path: Path,  # noqa: C901, PLR0912, PLR0915 (one check per provenance rule, in the order the protocol lists them)
              reviews, mapping, sc02_manifest=None, sc02_features=None, auto_drafts=()):
    """Main T1/T2 use cue reviews. A main T0 or an SC02 clip uses an auto-label review when one is supplied
    (with the frozen drafts it reviewed), otherwise GOLD consensus records. SC02 GOLD may use its own locked
    manual version (`sc02_manual_version`); everything reviewed now uses `manual_version`."""
    manual = config.get("manual_version")
    if not manual or not str(config.get("protocol_version", "")).startswith("D071"):
        raise ValueError("Use a D071 protocol and a locked manual version")
    main = read_manifest(manifest_path)
    supplement = read_manifest(sc02_manifest) if sc02_manifest else {}
    if set(main) & set(supplement):
        raise ValueError("Blind IDs must be unique across collections")
    register = read_register(register_path)
    by_kind = {kind: defaultdict(list) for kind in REVIEW_KINDS}
    for record in load_records(reviews):
        kind = review_kind(record)
        if kind is None:
            raise ValueError("Review files must be cue or auto-label reviews")
        by_kind[kind][record.get("clip_id")].append(record)
    auto_draft_records = load_records(auto_drafts)
    cue_ids, auto_ids, baseline_speakers = set(), set(), []
    joined, gold_manifest = {}, {}
    for blind, row in (main | supplement).items():
        source, speaker = row["source_clip_id"], row["participant_id"]
        key = source if blind in main else blind  # what the reviewer saw: the intake clip or the masked SC02 file
        if blind in main:
            field = register.get(source, {})
            take = field_take(source, speaker, register, mapping)
            if take == "T3":
                raise ValueError(f"{source}: use the S3 audio runner for T3")
            mode = field_speech_mode(field, take)
            if row["source_end_s"] > float(field["duration_s"]) + EDGE_TOL_S:
                raise ValueError(f"{source}: manifest exceeds registered duration")
            full = row["source_offset_s"] == 0 and abs(row["source_end_s"] - float(field["duration_s"])) <= EDGE_TOL_S
            if take == "T0":
                baseline_speakers.append(mapping[speaker])
                if key in by_kind["auto"]:
                    if not full:
                        raise ValueError(f"{source}: auto-label review times require the full intake clip")
                    auto_ids.add(key)
            else:
                if not full:
                    raise ValueError(f"{source}: cue review times require the full intake clip")
                cue_ids.add(source)
        else:
            # SC02 group names are not padded the same way (G01 … G07, G8); G09 is the team group.
            match = re.fullmatch(r"G(\d{1,2})_(P\d{2})_(S\d{2})_T\d+", source)
            if not match or int(match[1]) == 9 or match[2] != speaker:
                raise ValueError(f"{source}: inconsistent screened SC02 clip")
            mode = "natural" if match[3] == "S01" else "scripted"
            if key in by_kind["auto"]:
                auto_ids.add(key)
        if source not in cue_ids and key not in auto_ids:
            gold_manifest[blind] = row
        joined[blind] = (row, mode, key)
    cohort = {mapping[r["participant_id"]] for r in main.values()}
    if len(cohort) != config["primary_speakers"] or Counter(baseline_speakers) != Counter({s: 1 for s in cohort}):
        raise ValueError("Expected one primary T0 baseline take per confirmed person in the locked cohort")
    if set(by_kind["cue"]) != cue_ids:
        raise ValueError("Selected scripted visual takes and cue review files do not match")
    if set(by_kind["auto"]) != auto_ids:
        raise ValueError("Auto-label reviews must belong to selected T0 or SC02 clips")
    if auto_ids - {d.get("clip_id") for d in auto_draft_records}:
        raise ValueError("Supply the frozen auto-label drafts that each review checked")
    # D-076: an SC02 clip with human labels (the pilot PV01 clips) keeps them; the owner's review of such a clip
    # measures anchoring in the audit and must not replace the three-rater consensus here.
    labelled = {r.get("blind_id") for r in load_records(labels)}
    if both := sorted(b for b in supplement if joined[b][2] in auto_ids and b in labelled):
        raise ValueError(f"{', '.join(both)}: SC02 clips with human labels take no auto-label review here (audit only)")
    versions = {blind: manual if blind in main else config.get("sc02_manual_version") or manual for blind in gold_manifest}
    consensus, reviewers = _validated_consensus(labels, gold_manifest, versions) if gold_manifest else ({}, {})
    drafts, clips, hashes, models = {}, [], set(), defaultdict(list)
    for blind, (row, mode, key) in joined.items():
        source, speaker = row["source_clip_id"], row["participant_id"]
        duration = row["masked_media_duration_s"]
        frames, meta = read_features(source, (sc02_features or features) if blind in supplement else features)
        if blind in main and (not register[source].get("mp4_sha256")
                              or meta.get("source", {}).get("sha256") != register[source]["mp4_sha256"]):
            raise ValueError(f"{source}: extracted media differs from the registered MP4")
        models[landmark_models(meta)].append(source)
        if source in cue_ids:
            if speaker not in drafts:
                drafts[speaker] = load_records([register_path.parent / "drafts" / f"{speaker}_cue_draft.jsonl"])
            spans = _review_spans(by_kind["cue"][source], drafts[speaker], source, duration, manual)
            source_tier = "CUE_REVIEWED"
        elif key in auto_ids:
            spans = _review_spans(by_kind["auto"][key], auto_draft_records, key, duration, manual, kind="auto")
            source_tier = "AUTO_REVIEWED"
        else:
            spans = gold_spans(blind, duration, consensus, reviewers)
            source_tier = "GOLD_MANUAL"
        if not any(spans.values()):
            continue  # Every draft was rejected. There is no labelled visual time.
        clips.append(Clip(blind, mapping.get(speaker, speaker), mode == "natural", row["source_offset_s"], duration, frames, spans,
                          source_tier, "SC02" if blind in supplement else "D071", mode))
        hashes.add(meta["feature_set_sha256"])
    if len(hashes) != 1 or not all(hashes):
        raise ValueError("Use one extractor feature-set version for all D071 and SC02 clips")
    if len(models) != 1:  # D-089: e.g. pose lite and pose full mixed in one run
        sets = "; ".join(f"{key} ({len(ids)} clips, e.g. {ids[0]})" for key, ids in sorted(models.items()))
        raise ValueError(f"Use one set of landmark model files for all clips: {sets}")
    summary = _action_summary(by_kind["cue"])
    summary["landmark_models"] = next(iter(models))
    summary["auto_label_review"] = _action_summary(by_kind["auto"])
    return clips, hashes.pop(), summary
