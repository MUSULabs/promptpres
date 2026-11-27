"""One grouping key per person, so the same person never sits on both sides of a speaker-disjoint split.

D-071 gives new recordings new IDs (N01-N15) even when the person already appears in SC02 (P02-P20). The
private mapping table says which IDs belong to the same person. It is a CSV with two columns:

    source_id,speaker_key
    N07,P05
    N11,P12

IDs not in the table are their own key. The table stays private (outside git); results record only its
SHA-256 and how many IDs it merged, never its rows.
"""
from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path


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


def merge_speakers(clips: list, mapping: dict[str, str]) -> list:
    """Return copies of the clips with `speaker` replaced by the person key (dataclass clips only)."""
    return [replace(clip, speaker=speaker_key(clip.speaker, mapping)) for clip in clips]
