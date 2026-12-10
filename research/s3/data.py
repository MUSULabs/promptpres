"""Read the private S3 dataset: a clip manifest, human filler events, worker audio/transcript/VAD files.

Manifest CSV (paths relative to the manifest file):

    clip_id,speaker_id,take,wav,transcript,vad
    N01_T03,N01,natural,N01_T03/audio.wav,N01_T03/transcript.json,N01_T03/vad.json

- take: natural or scripted for legacy clips, read_baseline or read_cued for D-071 reading clips
- wav: 16 kHz mono PCM16 (the worker's audio.wav); transcript: the worker's transcript.json ({"words": [...]});
  vad: the worker's vad.json ({"segments": [...]}), optional (without it the transcript+acoustic rule is skipped)
- optional is_team_member: true rows are refused (G09 never enters a reported metric)

Human events use eval/templates/gt_events.csv (clip_id, criterion, start_s, end_s, label). Only S3 rows are
read. Rows whose label is a filled pause from thresholds S3 filler_tokens (เอ่อ, อ่า, อืม, เอิ่ม, uh, um;
lengthened spellings count) are the target; contextual verbal tics (แบบว่า ...) are lexical words that an
audio detector is not meant to find, so they are counted and left out. A row with empty times says the
clip was checked and had no event. A clip with no S3 row at all was not checked and stops the run.
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

from research.model.speakers import field_speech_mode, field_take, speaker_key
from worker.extract.fillers import normalise
from worker.prep import load_wav

from .synthetic import AudioClip

TRUE = {"true", "1", "yes"}


def _rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(line for line in handle if line.strip() and not line.startswith("#")))


def read_events(path: Path, tokens: list[str]) -> tuple[dict[str, list[tuple[float, float]]], dict[str, int]]:
    """Filled-pause events per checked clip, and how many lexical (contextual) S3 events were left out."""
    wanted = {normalise(token) for token in tokens}
    events, lexical = defaultdict(list), defaultdict(int)
    for row in _rows(path):
        if row.get("criterion", "").strip() != "S3":
            continue
        clip = row["clip_id"].strip()
        events.setdefault(clip, [])
        start, end = row.get("start_s", "").strip(), row.get("end_s", "").strip()
        if not start:
            continue
        if normalise(row.get("label", "")) in wanted:
            begin, finish = float(start), float(end or start)
            if finish < begin:
                raise ValueError(f"S3 event ends before it starts in {clip}")
            events[clip].append((begin, finish))
        else:
            lexical[clip] += 1
    return {clip: sorted(items) for clip, items in events.items()}, dict(lexical)


def _check_take(row: dict) -> bool:
    take = row.get("take", "").strip().lower()
    if take not in {"natural", "scripted", "read_baseline", "read_cued"}:
        raise ValueError(f"Take must be natural or scripted for legacy clips, or read_baseline/read_cued for D-071 reading: {row.get('clip_id')}")
    if row.get("is_team_member", "").strip().lower() in TRUE or row.get("clip_id", "").startswith("G09_"):
        raise ValueError("Team footage cannot enter the S3 experiment")
    return take == "natural"


def load_clips(manifest: Path, events_csv: Path, tokens: list[str], mapping: dict[str, str], *, register=None) -> tuple[list[AudioClip], dict]:
    events, lexical = read_events(events_csv, tokens)
    clips, base = [], manifest.parent
    rows = _rows(manifest)
    if len({row["clip_id"] for row in rows}) != len(rows) or not rows:
        raise ValueError("The S3 manifest needs unique clip IDs and at least one clip")
    for row in rows:
        clip_id = row["clip_id"].strip()
        if clip_id not in events:
            raise ValueError(f"No human S3 check for {clip_id}; add a row with empty times if it has no filler")
        natural = _check_take(row)
        mode = row["take"].strip().lower()
        is_field = bool(re.fullmatch(r"N\d{2}_T[0-3]_\d{2}", clip_id))
        if is_field:
            take = field_take(clip_id, row["speaker_id"].strip(), register or {}, mapping)
            if mode != field_speech_mode((register or {})[clip_id], take):
                raise ValueError(f"{clip_id}: take type differs from the field register")
        samples, rate = load_wav(base / row["wav"])
        words = json.loads((base / row["transcript"]).read_text(encoding="utf-8")).get("words") or []
        vad = row.get("vad", "").strip()
        segments = json.loads((base / vad).read_text(encoding="utf-8")).get("segments") if vad else None
        clips.append(AudioClip(clip_id, speaker_key(row["speaker_id"].strip(), mapping), natural, samples, rate,
                               events[clip_id], words, segments, is_field, mode))
    return clips, {"lexical_events_left_out": sum(lexical.get(clip.key, 0) for clip in clips)}
