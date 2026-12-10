"""Join private GOLD spans to the extractor's source-time grid."""
from __future__ import annotations

import csv
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

from research.agreement_report import EPS, LAYERS
from research.validate_labels import EDGE_TOL_S, TIME_TOL_S, load_records, validate
from worker.criteria.n2 import per_second

GROUPS = {"N1_function": ("hand_position", "hand_dynamics"), "N2_direction": ("head", "eyes")}
LEGACY_LABELS = {"front": "CAMERA_REGION", "down": "NOTES", "side": "OTHER", "up_other": "OTHER", "none": "UNOBSERVABLE"}
STATS = ("mean", "median", "std", "min", "max")
# Labels from a human review of drafts cover only the time the reviewer kept; the rest is "unreviewed".
REVIEWED_SOURCES = ("CUE_REVIEWED", "AUTO_REVIEWED")


@dataclass
class Clip:
    key: str
    speaker: str
    natural: bool
    offset: float
    duration: float
    frames: pd.DataFrame
    spans: dict[str, list[dict]]
    label_source: str = "GOLD_MANUAL"
    collection: str = "SC02"
    speech_mode: str | None = None


def read_manifest(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(line for line in handle if line.strip() and not line.startswith("#")))
    manifest = {row["blind_id"]: row for row in rows}
    if not manifest or len(manifest) != len(rows):
        raise ValueError("The GOLD manifest must have unique blind IDs and at least one clip")
    if len({row["source_clip_id"] for row in rows}) != len(rows):
        raise ValueError("A source clip cannot enter the GOLD experiment twice")
    for row in rows:
        for key in ("source_offset_s", "source_end_s", "masked_media_duration_s"):
            row[key] = float(row[key])
        offset, end, duration = (row[key] for key in ("source_offset_s", "source_end_s", "masked_media_duration_s"))
        if not (all(map(math.isfinite, (offset, end, duration))) and 0 <= offset < end and duration > 0
                and abs(end - offset - duration) <= EDGE_TOL_S):
            raise ValueError("Manifest source times and masked duration do not agree")
        if row["is_team_member"].strip().lower() not in {"false", "true", "0", "1", "no", "yes"}:
            raise ValueError("Manifest team status is missing or invalid")
        if row["is_team_member"].strip().lower() in {"true", "1", "yes"}:
            raise ValueError("Team footage cannot enter the primary experiment")
    return manifest


def _coverage_check(spans: list[dict], duration: float, layer: str) -> list[dict]:
    spans = sorted(spans, key=lambda row: row["start_s"])
    if not spans or spans[0]["start_s"] > EDGE_TOL_S or duration - spans[-1]["end_s"] > EDGE_TOL_S:
        raise ValueError(f"Incomplete consensus coverage for {layer}")
    for left, right in pairwise(spans):
        gap = right["start_s"] - left["end_s"]
        if abs(gap) > TIME_TOL_S:
            raise ValueError(f"Consensus spans overlap or have a gap for {layer}")
    return spans


def _validated_consensus(record_files: list[Path], manifest: dict, version: str | dict) -> tuple[dict, dict]:
    """version is the locked manual, or a blind_id -> manual map when collections were labelled under different
    locked versions (D-076: the SC02 pilot under V1.0, the field cohort under V1.1)."""
    records = load_records(record_files)
    versions = version if isinstance(version, dict) else dict.fromkeys(manifest, version)
    if not records or any(r.get("tier") != "GOLD_MANUAL" or not versions.get(r.get("blind_id"))
                          or r.get("manual_version") != versions[r["blind_id"]] for r in records):
        raise ValueError("Provide only GOLD records from the locked manual, including the independent source records")
    problems = validate(records, manifest)
    if problems:
        raise ValueError(f"GOLD records failed semantic validation: {problems[0]}")
    consensus = defaultdict(list)
    reviewers = defaultdict(set)
    for rec in records:
        key = rec["blind_id"], rec["layer"]
        if rec["record_role"] == "consensus":
            consensus[key].append(rec)
        elif rec["record_role"] == "independent":
            reviewers[key].add(rec["reviewer_id"])
    return consensus, reviewers


def gold_spans(blind_id: str, duration: float, consensus: dict, reviewers: dict) -> dict:
    if any(len(reviewers[blind_id, layer]) < 2 for layer in LAYERS):
        raise ValueError("Every GOLD clip needs at least two independent reviewers per primary layer")
    return {layer: _coverage_check(consensus[blind_id, layer], duration, layer) for layer in LAYERS}


def read_features(source: str, features: Path) -> tuple[pd.DataFrame, dict]:
    if not source or Path(source).name != source:
        raise ValueError("Invalid manifest source clip or speaker ID")
    meta = json.loads((features / f"{source}.meta.json").read_text(encoding="utf-8"))
    return pd.read_parquet(features / f"{source}.parquet"), meta


def landmark_models(meta: dict) -> str:
    """Name and hash of each landmark model file that produced a clip's features.

    feature_set_sha256 covers the extractor code, parameters and columns but not the model files, so
    pose lite and pose full give the same hash (D-084, D-089). This key tells them apart.
    """
    models = meta.get("models") or []
    if not models or not all(m.get("file") and m.get("sha256") for m in models):
        raise ValueError("Feature metadata does not record the landmark model files")
    return " ".join(f"{m['file']}={(m.get('url') or m['file']).rsplit('/', 1)[-1].removesuffix('.task')}"
                    f"@{m['sha256'][:12]}" for m in sorted(models, key=lambda m: m["file"]))


def _feature_clip(blind_id: str, row: dict, features: Path, consensus: dict, reviewers: dict) -> tuple[Clip, str]:
    duration = row["masked_media_duration_s"]
    spans = gold_spans(blind_id, duration, consensus, reviewers)
    frames, meta = read_features(row["source_clip_id"], features)
    return (Clip(blind_id, row["participant_id"], row["scenario"] == "S01", row["source_offset_s"], duration, frames, spans),
            meta["feature_set_sha256"])


def _check_sampling(manifest: dict, config: dict) -> None:
    samples = set()
    speakers = {row["participant_id"] for row in manifest.values()}
    if len(speakers) != config["primary_speakers"] or any(not speaker.strip() for speaker in speakers):
        raise ValueError("GOLD must cover the full primary speaker pool")
    for row in manifest.values():
        source, speaker = row["source_clip_id"], row["participant_id"]
        match = re.search(r"_(?:(P\d{2})_)?(S\d{2})(?:_|$)", source)
        if not match or (match[1] and match[1] != speaker):
            raise ValueError("Each source clip's scenario and speaker must match the manifest")
        if source.startswith("G09_"):
            raise ValueError("Team footage cannot enter the primary experiment")
        row["scenario"] = match[2]
        samples.add((speaker, match[2]))
    expected = {(speaker, scenario) for speaker in speakers for scenario in config["gold_scenarios"]}
    if samples != expected or len(samples) != len(manifest):
        raise ValueError("GOLD needs exactly one clip per speaker and scenario listed in the locked config")


def load_gold(manifest_path: Path, record_files: list[Path], features: Path, config: dict) -> tuple[list[Clip], str]:
    version = config.get("manual_version")
    if not version:
        raise ValueError("Freeze the final annotation manual and set manual_version before a GOLD run")
    manifest = read_manifest(manifest_path)
    _check_sampling(manifest, config)
    consensus, reviewers = _validated_consensus(record_files, manifest, version)

    clips, feature_hashes = [], set()
    for blind_id, row in manifest.items():
        clip, feature_hash = _feature_clip(blind_id, row, features, consensus, reviewers)
        clips.append(clip)
        feature_hashes.add(feature_hash)
    if len(feature_hashes) != 1 or not all(feature_hashes):
        raise ValueError("Use one extractor feature-set version for the entire experiment")
    natural = [clip.speaker for clip in clips if clip.natural]
    if len(natural) != config["primary_speakers"] or len(set(natural)) != len(natural):
        raise ValueError("The GOLD manifest needs one natural clip per primary speaker")
    return clips, feature_hashes.pop()


def window_label(spans: list[dict], start: float, end: float, mapping: dict) -> tuple[str | None, str]:
    seconds = defaultdict(float)
    for span in spans:
        overlap = min(end, span["end_s"]) - max(start, span["start_s"])
        if overlap <= EPS:
            continue
        if span["ambiguous"]:
            return None, "ambiguous"
        label = span["final_label"]
        seconds[mapping.get(label, label)] += overlap
    for label, covered in seconds.items():
        if covered > (end - start) / 2 + EPS:
            return label, "eligible"
    return None, "transition"


def feature_names(layer: str, config: dict, *, full: bool) -> list[str]:
    groups = GROUPS[layer] if full else GROUPS[layer][:1]
    return [f"{name}__{stat}" for group in groups for name in config["features"][group] for stat in STATS]


def _add_hand_rule_inputs(frames: pd.DataFrame, minimum_speed: float) -> pd.DataFrame:
    waist_y = (frames[["p_l_hip_y", "p_r_hip_y"]].mean(axis=1) - frames[["p_l_sh_y", "p_r_sh_y"]].mean(axis=1))
    waist_y = waist_y / frames["sw_ref_px"].where(frames["sw_ref_px"] > 0)
    face_distances, above_waist = [], []
    for side in ("l", "r"):
        speed = frames[f"{side}_wr_speed"]
        face_distances.append(frames[f"{side}_hand_face_d"].where(speed >= minimum_speed))
        above_waist.append(speed.where(frames[f"{side}_wr_ny"] < waist_y))
    moving = frames[["l_wr_speed", "r_wr_speed"]].max(axis=1) >= minimum_speed
    return frames.assign(
        rule_above_speed=pd.concat(above_waist, axis=1).max(axis=1),
        rule_near_distance=pd.concat(face_distances + [frames["hands_d"].where(moving)], axis=1).min(axis=1),
    )


def _summaries(window: pd.DataFrame) -> dict:
    values = [window.mean(), window.median(), window.std(ddof=0), window.min(), window.max()]
    return {f"{name}__{stat}": value for stat, summary in zip(STATS, values) for name, value in summary.items()}


def build_windows(clips: list[Clip], layer: str, width: float, config: dict) -> pd.DataFrame:
    mapping = config["label_map"][layer]
    columns = [name for group in GROUPS[layer] for name in config["features"][group]]
    rows = []
    for clip in clips:
        if not clip.spans.get(layer):
            continue
        frames = clip.frames.sort_values("t_s", kind="stable")
        times = frames["t_s"].to_numpy()
        if not np.all(np.isfinite(times)) or np.any(np.diff(times) <= 0):
            raise ValueError("Feature timestamps must be finite and unique")
        numeric = frames[columns].astype(float).replace([np.inf, -np.inf], np.nan)
        if layer == "N1_function":
            hand = _add_hand_rule_inputs(frames, config["n1_heuristic"]["adaptor_min_speed"])
            numeric = numeric.join(hand[["rule_above_speed", "rule_near_distance"]])
        else:
            seen = frames["face_ok"].astype(bool) & np.isfinite(frames["yaw"]) & np.isfinite(frames["pitch"])
            legacy = per_second(frames.assign(face_ok=seen), config["n2_heuristic"]).set_index("sec")["label"].to_dict()

        hop = config["hop_s"]
        for index in range(math.floor((clip.duration - width + EPS) / hop) + 1):
            start, end = index * hop, index * hop + width
            lo, hi = times.searchsorted([clip.offset + start - EPS, clip.offset + end - EPS])
            label, state = window_label(clip.spans[layer], start, end, mapping)
            if clip.label_source in REVIEWED_SOURCES:
                covered = sum(max(0.0, min(end, s["end_s"]) - max(start, s["start_s"])) for s in clip.spans[layer])
                if covered < width - EPS:
                    label, state = None, "unreviewed"
            row = {"clip": clip.key, "speaker": clip.speaker, "natural": clip.natural,
                   "speech_mode": clip.speech_mode or ("natural" if clip.natural else "scripted"), "start_s": start, "end_s": end,
                   "label": label, "state": state, "label_source": clip.label_source, "collection": clip.collection,
                   **_summaries(numeric.iloc[lo:hi])}
            if layer == "N2_direction":
                middle = int(clip.offset + (start + end) / 2)
                value = LEGACY_LABELS[legacy.get(middle, "none")]
                row["legacy_label"] = mapping.get(value, value)
            rows.append(row)
    return pd.DataFrame(rows)


def label_classes(layer: str, config: dict) -> list[str]:
    mapping = config["label_map"][layer]
    if set(mapping) - set(LAYERS[layer]) or "UNOBSERVABLE" in mapping:
        raise ValueError("Label maps may merge observable classes only")
    if "UNOBSERVABLE" in mapping.values():
        raise ValueError("Observable classes cannot be merged into UNOBSERVABLE")
    return list(dict.fromkeys(mapping.get(label, label) for label in LAYERS[layer]))
