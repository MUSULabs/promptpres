"""Training table, leave-one-speaker-out proposals, smoothing into spans, and calibration."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from research.agreement_report import LAYERS
from research.model.experiment import make_estimator
from research.model.windows import (
    Clip,
    build_windows,
    feature_names,
    read_features,
    read_manifest,
)
from research.validate_labels import load_records

BIN_S = 0.5
MIN_SPAN_S = 1.0
TARGET_ACCURACY = 0.90
# Classes that are rare or easy to confuse; a proposal with one of them is always opened by the reviewer.
ALWAYS_CHECK = {"N1_function": {"ADAPTOR_MANIPULATION", "UNOBSERVABLE"}, "N2_direction": {"OTHER", "UNOBSERVABLE"}}
MODEL = "lightgbm"
PARAMS = {"num_leaves": 15, "min_child_samples": 20}
PLACEHOLDER = "UNLABELLED"


# ---------------------------------------------------------------- sources

def gold_clips(consensus_files, manifest_path: Path, features: Path) -> list[Clip]:
    """SC02 pilot clips with three-annotator consensus spans (ambiguous spans stay ambiguous)."""
    manifest = read_manifest(manifest_path)
    spans = defaultdict(lambda: {layer: [] for layer in LAYERS})
    for rec in load_records(consensus_files):
        if rec.get("record_role") == "consensus" and rec["layer"] in LAYERS:
            spans[rec["blind_id"]][rec["layer"]].append(
                {"start_s": rec["start_s"], "end_s": rec["end_s"], "final_label": rec["final_label"],
                 "ambiguous": rec["ambiguous"]})
    clips = []
    for blind, row in manifest.items():
        if blind not in spans:
            continue
        frames, _ = read_features(row["source_clip_id"], features)
        clips.append(Clip(blind, row["participant_id"], row["source_clip_id"].split("_")[2] == "S01",
                          row["source_offset_s"], row["masked_media_duration_s"], frames, spans[blind],
                          "GOLD_MANUAL", "SC02"))
    return clips


def field_packets(field_root: Path) -> dict[str, Path]:
    """speaker id -> current intake packet folder."""
    packets = {}
    for current in sorted(field_root.glob("*/current.json")):
        state = json.loads(current.read_text(encoding="utf-8"))
        packets[state["speaker_id"]] = current.parent / state["sha256"]
    return packets


def register_rows(packet: Path) -> list[dict]:
    with (packet / "register.csv").open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def cue_clips(field_root: Path) -> list[Clip]:
    """Scripted T1/T2 takes labelled by their scenario cues only (unreviewed drafts, full cue spans)."""
    clips = []
    for speaker, packet in field_packets(field_root).items():
        drafts = load_records([packet / "drafts" / f"{speaker}_cue_draft.jsonl"])
        for row in register_rows(packet):
            if row["take"] not in {"T1", "T2"}:
                continue
            spans = {layer: [] for layer in LAYERS}
            for d in drafts:
                if d["clip_id"] == row["clip_id"] and d["layer"] in LAYERS and d["scope"] == "span":
                    spans[d["layer"]].append({"start_s": d["start_s"], "end_s": d["end_s"],
                                              "final_label": d["draft_label"], "ambiguous": False})
            if any(spans.values()):
                frames, _ = read_features(row["clip_id"], packet / "features")
                clips.append(Clip(row["clip_id"], speaker, False, 0.0, float(row["duration_s"]), frames, spans,
                                  "DRAFT_CUE", "D071"))
    return clips


def reviewed_clips(reviews, drafts, manifest_path: Path, features: Path, manual: str) -> list[Clip]:
    """SC02 clips after the owner's auto-label review (used to build proposer v2)."""
    from research.model.d071 import _review_spans

    manifest = read_manifest(manifest_path)
    by_clip = defaultdict(list)
    for rec in load_records(reviews):
        by_clip[rec["clip_id"]].append(rec)
    draft_records = load_records(drafts)
    clips = []
    for blind, records in by_clip.items():
        row = manifest[blind]
        spans = _review_spans(records, draft_records, blind, row["masked_media_duration_s"], manual, kind="auto")
        frames, _ = read_features(row["source_clip_id"], features)
        clips.append(Clip(blind, row["participant_id"], row["source_clip_id"].split("_")[2] == "S01",
                          row["source_offset_s"], row["masked_media_duration_s"], frames, spans, "AUTO_REVIEWED", "SC02"))
    return clips


def target_clip(key: str, speaker: str, offset: float, duration: float, frames: pd.DataFrame) -> Clip:
    """An unlabelled clip to propose for: one placeholder span lets the window builder cover all of it."""
    whole = [{"start_s": 0.0, "end_s": duration, "final_label": PLACEHOLDER, "ambiguous": False}]
    return Clip(key, speaker, False, offset, duration, frames, {layer: whole for layer in LAYERS}, "TARGET", "TARGET")


# ---------------------------------------------------------------- windows and models

def window_table(clips: list[Clip], layer: str, width: float, config: dict, mapping: dict | None = None) -> pd.DataFrame:
    table = build_windows(clips, layer, width, config)
    if table.empty:
        return table
    # Unreviewed cue drafts train only on windows that sit wholly inside one cue span: a window across a cue
    # change or a gap between cues may hold the speaker's reaction, which the cue does not describe.
    cues = {c.key: c.spans[layer] for c in clips if c.label_source == "DRAFT_CUE"}
    if cues:
        inside = [clip not in cues or any(s["start_s"] <= start + 1e-6 and end <= s["end_s"] + 1e-6 for s in cues[clip])
                  for clip, start, end in zip(table["clip"], table["start_s"], table["end_s"])]
        crossing = ~np.array(inside) & (table["state"] == "eligible").to_numpy()
        table.loc[crossing, "label"] = None
        table.loc[crossing, "state"] = "transition"
    if mapping:
        table["speaker"] = table["speaker"].map(lambda s: mapping.get(s, s))
    return table


def fit(train: pd.DataFrame, layer: str, config: dict):
    rows = train[train["state"] == "eligible"]
    columns = feature_names(layer, config, full=True)
    model = make_estimator(MODEL, PARAMS, config)
    model.fit(rows[columns], rows["label"])
    return model, columns


def predict_without_speaker(train: pd.DataFrame, target: pd.DataFrame, layer: str, config: dict) -> pd.DataFrame:
    """Window probabilities for each target speaker from a model that never saw that speaker."""
    out = []
    for speaker, rows in target.groupby("speaker", sort=True):
        model, columns = fit(train[train["speaker"] != speaker], layer, config)
        probs = model.predict_proba(rows[columns])
        frame = rows[["clip", "speaker", "start_s", "end_s"]].copy()
        for i, label in enumerate(model.classes_):
            frame[f"p:{label}"] = probs[:, i]
        out.append(frame)
    return pd.concat(out, ignore_index=True)


# ---------------------------------------------------------------- bins and spans

def bin_probs(windows: pd.DataFrame, duration: float) -> tuple[np.ndarray, list[str]]:
    """Average the probabilities of every window covering each 0.5 s bin centre."""
    labels = [c[2:] for c in windows.columns if c.startswith("p:")]
    values = windows[[f"p:{label}" for label in labels]].to_numpy()
    n_bins = max(1, int(np.ceil(duration / BIN_S - 1e-9)))
    out = np.zeros((n_bins, len(labels)))
    starts, ends = windows["start_s"].to_numpy(), windows["end_s"].to_numpy()
    for b in range(n_bins):
        centre = min((b + 0.5) * BIN_S, duration - 1e-6)
        hit = (starts <= centre) & (centre < ends)
        if not hit.any():  # the clip tail after the last full window
            hit = ends == ends.max()
        out[b] = values[hit].mean(axis=0)
    return out, labels


def smooth(probs: np.ndarray, min_bins: int) -> np.ndarray:
    """Argmax per bin, then fold every run shorter than min_bins into the neighbour it resembles most."""
    labels = probs.argmax(axis=1)
    while True:
        runs = _runs(labels)
        short = [r for r in runs if r[1] - r[0] < min_bins]
        if len(runs) == 1 or not short:
            return labels
        start, end, _ = min(short, key=lambda r: (r[1] - r[0], r[0]))
        index = runs.index((start, end, labels[start]))
        options = []
        if index > 0:
            options.append(runs[index - 1][2])
        if index < len(runs) - 1:
            options.append(runs[index + 1][2])
        labels[start:end] = max(options, key=lambda lab: probs[start:end, lab].mean())


def _runs(labels: np.ndarray) -> list[tuple[int, int, int]]:
    runs, start = [], 0
    for i in range(1, len(labels) + 1):
        if i == len(labels) or labels[i] != labels[start]:
            runs.append((start, i, int(labels[start])))
            start = i
    return runs


def spans_for(probs: np.ndarray, labels: list[str], duration: float) -> list[dict]:
    chosen = smooth(probs, round(MIN_SPAN_S / BIN_S))
    spans = []
    for start, end, lab in _runs(chosen):
        spans.append({"start_s": round(start * BIN_S, 3), "end_s": round(min(end * BIN_S, duration), 3),
                      "label": labels[lab], "confidence": float(probs[start:end, lab].mean())})
    spans[-1]["end_s"] = round(duration, 3)
    return spans


def check_reason(layer: str, span: dict, threshold: float) -> str | None:
    if span["label"] in ALWAYS_CHECK[layer]:
        return "rare_class"
    if span["confidence"] < threshold:
        return "low_confidence"
    return None


# ---------------------------------------------------------------- calibration on held-out GOLD

def calibrate(rows: list[dict]) -> float:
    """Lowest span confidence at which unflagged GOLD time is at least TARGET_ACCURACY correct.

    rows: one per GOLD bin with span confidence, whether the span is a rare class, and correctness.
    """
    frame = pd.DataFrame(rows)
    for threshold in np.arange(0.40, 1.0001, 0.05):
        kept = frame[(frame["confidence"] >= threshold) & ~frame["rare"]]
        if len(kept) and kept["correct"].mean() >= TARGET_ACCURACY:
            return round(float(threshold), 2)
    return 1.01  # never confident enough: every span is checked


def gold_label_at(spans: list[dict], t: float) -> str | None:
    for span in spans:
        if span["start_s"] <= t < span["end_s"]:
            return None if span["ambiguous"] else span["final_label"]
    return None
