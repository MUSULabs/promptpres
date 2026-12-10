"""D-077: turn a pilot recorder ZIP into a main-set ZIP under a new speaker ID.

    python -X utf8 -m research.pilot_to_main N91_D071.zip N08 --out <folder>

The videos are copied byte for byte (their sha256 in session.json still holds); only the speaker ID in
names, session.json, steps.csv and markers.csv changes, the split becomes "main", and session.json records
where the ZIP came from. The original ZIP is never changed. The new ZIP then goes through field_handoff
like any other main-set ZIP.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from research import collector_intake as ci

MAIN = re.compile(r"^N(0[1-9]|[12][0-9]|30)$")


def convert(source: Path, new_id: str, out_dir: Path) -> Path:  # noqa: C901 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    data = ci.read_archive(source, allow_test=False)
    old_id = data["session"]["speaker_id"]
    if data["session"]["split"] != "pilot":
        raise ValueError(f"{source.name}: only a pilot ZIP can be moved into the main set")
    if not MAIN.match(new_id):
        raise ValueError("the new speaker ID must be N01-N30")
    target = out_dir / f"{new_id}_D071.zip"
    if target.exists():
        raise ValueError(f"{target} already exists")
    token = re.compile(rf"(?<![A-Za-z0-9]){old_id}(?![0-9])")

    def rename(text: str) -> str:
        text = token.sub(new_id, text)
        if old_id in text:
            raise ValueError(f"{old_id} is still in the text after renaming")
        return text

    session = json.loads(rename(json.dumps(data["session"], ensure_ascii=False)))
    session["split"] = "main"
    session["renamed_from"] = {"speaker_id": old_id, "split": "pilot", "zip_name": source.name,
                               "zip_sha256": ci.file_sha256(source), "decision": "D-077"}
    out_dir.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".zip.partial")
    with ZipFile(source) as old, ZipFile(partial, "w", ZIP_DEFLATED) as new:
        for name in old.namelist():
            if name == "session.json":
                new.writestr(name, json.dumps(session, ensure_ascii=False, indent=2))
            elif name in {"steps.csv", "markers.csv"}:
                new.writestr(name, rename(old.read(name).decode("utf-8")).encode("utf-8"))
            else:
                new.writestr(rename(name), old.read(name))
    try:
        checked = ci.read_archive(partial, allow_test=False)
        before = {clip[len(old_id):]: take["sha256"] for clip, take in data["takes"].items()}
        after = {clip[len(new_id):]: take["sha256"] for clip, take in checked["takes"].items()}
        if before != after or checked["session"]["speaker_id"] != new_id:
            raise ValueError("the videos of the new ZIP differ from the original")
    except Exception:
        partial.unlink()
        raise
    partial.rename(target)
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("zip", type=Path, help="pilot <speaker>_D071.zip (left unchanged)")
    ap.add_argument("new_id", help="main-set speaker ID, e.g. N08")
    ap.add_argument("--out", type=Path, required=True, help="folder for <new_id>_D071.zip")
    args = ap.parse_args(argv)
    print(convert(args.zip, args.new_id, args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
