"""Check the three D-069 pilot ZIPs and write a private agreement report."""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from promptpres_shared.json_files import atomic_json
from research.agreement_report import (
    build_report,
    read_manifest,
    write_csv,
    write_report,
)
from research.keylog_to_records import parse_keylog, records_from_keylog
from research.validate_labels import EDGE_TOL_S, load_manifest, record_hashes, validate

REVIEWERS = {"A1", "A2", "A3"}
PILOT_CLIPS = 15


def archive_keylogs(path: Path, manifest: dict) -> tuple[str, list[tuple[str, dict]]]:
    with ZipFile(path) as archive:
        entries = archive.infolist()
        names = [item.filename for item in entries]
        if len(names) != PILOT_CLIPS or len(set(names)) != len(names):
            raise ValueError(f"{path.name}: expected {PILOT_CLIPS} distinct JSON files")
        first = names[0].partition("_")[0]
        expected = {f"{first}_{blind}.json" for blind in manifest}
        if first not in REVIEWERS or set(names) != expected:
            raise ValueError(f"{path.name}: clip IDs or annotator do not match one complete pilot ZIP")
        # Read the known names in-place. No archive paths are extracted to the workspace.
        logs = [(name, parse_keylog(name, json.loads(archive.read(name)))) for name in sorted(names)]
    for name, data in logs:
        duration = float(data["media_duration_s"])
        expected_s = manifest[data["blind_id"]]["masked_media_duration_s"]
        if not math.isfinite(duration) or abs(duration - expected_s) > EDGE_TOL_S:
            raise ValueError(f"{name}: playback duration does not match the manifest")
    return first, logs


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs=3, type=Path, help="one ZIP exported by each annotator")
    parser.add_argument("--manifest", required=True, type=Path, help="private custodian pilot manifest")
    parser.add_argument("--out", required=True, type=Path, help="new private output directory")
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error("--out must be a new directory")
    clips, have_speakers = read_manifest(args.manifest)
    if len(clips) != PILOT_CLIPS or not have_speakers:
        raise ValueError("Use the 15-item custodian manifest with speaker IDs, so coverage is counted by person")
    manifest = load_manifest(args.manifest)
    archives = [archive_keylogs(path, manifest) for path in args.archives]
    if {reviewer for reviewer, _ in archives} != REVIEWERS:
        raise ValueError("Provide one complete ZIP each from A1, A2 and A3")
    records, times = [], []
    for _, logs in sorted(archives):
        for name, data in logs:
            records.extend(records_from_keylog(data, name, manifest))
            times.append({"annotator_id": data["annotator_id"], "blind_id": data["blind_id"],
                          "work_minutes": round(float(data.get("work_seconds", 0)) / 60, 1)})
    if len({record["manual_version"] for record in records}) != 1:
        raise ValueError("All pilot labels must use the same manual version")
    problems = validate(records, manifest)
    if problems:
        raise ValueError(f"Pilot records failed validation: {problems[0]}")
    layers = build_report(records, clips)
    args.out.mkdir(parents=True)
    (args.out / "independent.jsonl").write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    atomic_json(args.out / "record_hashes.json", record_hashes(records, {}))
    write_csv(args.out / "work_times.csv", times)
    write_report(layers, args.out, sorted(REVIEWERS), Counter(), have_speakers, len(clips))
    print(f"Validated {len(times)} pilot keylogs. Agreement report: {args.out / 'agreement_report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
