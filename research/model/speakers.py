"""One grouping key per person, so the same person never sits on both sides of a speaker-disjoint split.

D-071 gives new recordings new IDs (N01-N30 since D-075) even when the person already appears in SC02 (P02-P20). The
private mapping table says which IDs belong to the same person. It is a CSV with two columns:

    source_id,speaker_key
    N07,P05
    N11,P12

IDs not in the table are their own key. The table stays private (outside git); results record only its
SHA-256 and how many IDs it merged, never its rows.
"""
from __future__ import annotations

import csv
import re
from dataclasses import replace
from pathlib import Path

from research.collector_intake import speech_mode


def load_speaker_map(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.DictReader(line for line in handle if line.strip() and not line.startswith("#"))]
    mapping = {}
    for row in rows:
        source, key = (row.get("source_id") or "").strip(), (row.get("speaker_key") or "").strip()
        if not source or not key:
            raise ValueError("Every speaker-map row needs source_id and speaker_key")
        if source in mapping and mapping[source] != key:
            raise ValueError(f"Speaker map gives two keys for {source}")
        mapping[source] = key
    chained = {key for key in mapping.values() if mapping.get(key, key) != key}
    if chained:
        raise ValueError("Speaker map keys must be final keys, not IDs that map again")
    return mapping


def speaker_key(source_id: str, mapping: dict[str, str]) -> str:
    return mapping.get(source_id, source_id)


def field_take(source: str, speaker: str, register: dict, mapping: dict) -> str:
    field = register.get(source, {})
    match = re.fullmatch(r"(N(?:0[1-9]|[12][0-9]|30))_(T[0-3])_\d{2}", source)
    if (not match or (speaker, field.get("take")) != match.groups() or field.get("speaker_id") != speaker
            or field.get("split") != "main" or field.get("team_member", "").lower() != "false"
            or field.get("consent_paper_signed", "").lower() != "true" or float(field["time_scale"]) != 1):
        raise ValueError(f"{source}: expected a non-team, consented main take from the register")
    if speaker not in mapping:
        raise ValueError(f"{speaker}: confirm identity with a speaker-map entry (self if new)")
    return field["take"]


def field_speech_mode(row: dict, take: str) -> str:
    expected = speech_mode(row.get("scenario_version"), take)
    if row.get("speech_mode") not in {None, "", expected}:
        raise ValueError("Speech mode disagrees with the registered D-071 scenario")
    return expected


def merge_speakers(clips: list, mapping: dict[str, str]) -> list:
    """Return copies of the clips with `speaker` replaced by the person key (dataclass clips only)."""
    return [replace(clip, speaker=speaker_key(clip.speaker, mapping)) for clip in clips]
