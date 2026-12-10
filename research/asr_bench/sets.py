"""Data sets for the ASR benchmark (D-079).

Set A = D-071 read-aloud takes. Each take is one wav (16 kHz mono PCM16) plus steps.csv, whose cue rows give the
exact on-screen text (`reading_th`) and when it was on screen (`onset_s`/`offset_s`, seconds from video start).
Stage directions in the script such as [หายใจเข้า] or [หยุด 2 วินาที] are not spoken and are removed.
This audio belongs to participants: it is read and transcribed on this computer only.

Set B = G09 team clips with a verbatim transcript the team typed (fillers written as heard), listed in a manifest
(clip_id,wav,transcript,cloud_ok; paths relative to the manifest). Only rows with cloud_ok = true may go to an API.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

DIRECTION = re.compile(r"\[[^\]]*\]")       # [หายใจเข้า], [หยุด 2 วินาที]: read as an action, never spoken
TRUE = {"true", "1", "yes"}


@dataclass
class Step:
    code: str            # READ_BASELINE, GESTURE, FILLER, CONFUSER, SPEECH, ...
    variant: str         # er, aa, um_ack, breath, ...
    onset_s: float
    offset_s: float
    text: str            # script text with stage directions removed


@dataclass
class Take:
    clip_id: str         # N01_T3_01
    speaker: str
    take: str            # T0 (normal reading) or T1-T3 (reading with on-screen cues)
    wav: Path
    steps: list[Step] = field(default_factory=list)


@dataclass
class Clip:              # set B
    clip_id: str
    wav: Path
    reference: str       # verbatim transcript
    cloud_ok: bool


def _rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(line for line in handle if line.strip() and not line.startswith("#")))


def spoken_script(text: str) -> str:
    return DIRECTION.sub(" ", text).strip()


def read_set_a(root: Path, keep: list[str] | None = None) -> list[Take]:
    """Every take that has both a wav and cue rows. Layout: <speaker>/<hash>/sessions/<speaker>/steps.csv and
    <speaker>/<hash>/audio/<clip_id>.wav. keep = take names to read (T0, T3), all when None."""
    takes = []
    for steps_csv in sorted(root.glob("*/*/sessions/*/steps.csv")):
        audio_dir = steps_csv.parents[2] / "audio"
        by_clip: dict[str, Take] = {}
        for row in _rows(steps_csv):
            if row["kind"] != "cue" or not row["reading_th"].strip() or (keep and row["take"] not in keep):
                continue
            clip = row["clip_id"]
            if clip not in by_clip:
                by_clip[clip] = Take(clip, row["speaker_id"], row["take"], audio_dir / f"{clip}.wav")
            by_clip[clip].steps.append(Step(row["code"], row["variant"], float(row["onset_s"]),
                                            float(row["offset_s"]), spoken_script(row["reading_th"])))
        for take in by_clip.values():
            if take.wav.exists():
                take.steps.sort(key=lambda s: s.onset_s)
                takes.append(take)
    return sorted(takes, key=lambda t: t.clip_id)


def read_set_b(manifest: Path) -> list[Clip]:
    clips = []
    for row in _rows(manifest):
        base = manifest.parent
        reference = (base / row["transcript"]).read_text(encoding="utf-8")
        clips.append(Clip(row["clip_id"], (base / row["wav"]).resolve(), reference,
                          row.get("cloud_ok", "").strip().lower() in TRUE))
    return clips
