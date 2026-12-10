"""Validate all nine supplemental SC02 kits and retain their independent labels."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from promptpres_shared.json_files import atomic_json
from research.agreement_report import write_csv
from research.keylog_to_records import records_from_keylog
from research.pilot_intake import PILOT_CLIPS, REVIEWERS, archive_keylogs
from research.private_output import new_private_output
from research.screen_sc02 import kit_batches
from research.validate_labels import load_manifest, record_hashes, validate

CLIPS = 3 * PILOT_CLIPS
KITS = 3 * len(REVIEWERS)


def expected_kits(order_path: Path, manifest: dict) -> dict:
    if len(manifest) != CLIPS:
        raise ValueError(f"the supplemental manifest needs {CLIPS} distinct masked clips")
    with order_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(line for line in handle if line.strip() and not line.startswith("#"))
        rows = [row | {"position": int(row["position"])} for row in reader]
    if len(rows) != CLIPS * len(REVIEWERS) or {row["annotator_id"] for row in rows} != REVIEWERS:
        raise ValueError("the order file needs 45 rows each for A1, A2 and A3")
    for reviewer in REVIEWERS:
        assignments = [row for row in rows if row["annotator_id"] == reviewer]
        positions = {row["position"] for row in assignments}
        if positions != set(range(1, CLIPS + 1)) or {row["blind_id"] for row in assignments} != set(manifest):
            raise ValueError(f"{reviewer}: positions and clip IDs must cover the whole supplemental set once")
    return {
        frozenset(f"{reviewer}_{blind}.json" for blind in ids):
        ((reviewer, batch), {blind: manifest[blind] for blind in ids})
        for (reviewer, batch), ids in kit_batches(rows).items()
    }


def receive(archives: list[Path], manifest_path: Path, order_path: Path, output: Path) -> Path:
    out = new_private_output(output, "sc02-annotations")
    manifest = load_manifest(manifest_path)
    expected = expected_kits(order_path, manifest)
    if len(archives) != KITS:
        raise ValueError(f"provide all {KITS} supplemental kit ZIPs together")
    submissions = {}
    for path in archives:
        with ZipFile(path) as archive:
            names = archive.namelist()
        signature = frozenset(names)
        if len(names) != PILOT_CLIPS or len(signature) != PILOT_CLIPS or signature not in expected:
            raise ValueError(f"{path.name}: files do not match one complete assigned SC02 kit")
        batch, batch_manifest = expected[signature]
        if batch in submissions:
            raise ValueError(f"duplicate submission for {batch[0]} batch {batch[1]}")
        _, submissions[batch] = archive_keylogs(path, batch_manifest)

    records, times = [], []
    for (reviewer, batch), logs in sorted(submissions.items()):
        for name, keylog in logs:
            records.extend(records_from_keylog(keylog, name, manifest))
            times.append({"annotator_id": reviewer, "batch": batch, "blind_id": keylog["blind_id"],
                          "work_minutes": round(float(keylog.get("work_seconds", 0)) / 60, 1)})
    versions = {record["manual_version"] for record in records}
    if len(versions) != 1:
        raise ValueError("all supplemental labels must use the same manual version")
    problems = validate(records, manifest)
    if problems:
        raise ValueError(f"supplemental records failed validation: {problems[0]}")

    out.mkdir(parents=True, exist_ok=False)
    (out / "independent.jsonl").write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8",
    )
    atomic_json(out / "record_hashes.json", record_hashes(records, {}))
    write_csv(out / "work_times.csv", times)
    report = [
        "# การรับป้าย SC02 เสริม", "",
        f"ตรวจครบ {len(submissions)}/{KITS} ZIP · {len(times)} keylogs · {len(manifest)} คลิป",
        f"คู่มือ {next(iter(versions))} · {len(records)} records", "",
        "| ผู้ติดป้าย | ZIP | คลิป |", "|---|---:|---:|",
        *(f"| {reviewer} | 3 | {CLIPS} |" for reviewer in sorted(REVIEWERS)), "",
        "ข้อมูลชุดนี้เป็นป้ายอิสระก่อนตัดสิน ให้เลือกคู่ป้ายและจัดทำ consensus ตามโปรโตคอลในขั้นถัดไป",
    ]
    (out / "coverage.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs=KITS, type=Path)
    parser.add_argument("--manifest", required=True, type=Path, help="private sc02_set_v1.csv")
    parser.add_argument("--order", required=True, type=Path, help="private sc02_set_v1_annotator_order.csv")
    parser.add_argument("--out", required=True, type=Path, help="new private output directory")
    args = parser.parse_args(argv)
    try:
        out = receive(args.archives, args.manifest, args.order, args.out)
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        parser.exit(2, f"รับป้าย SC02 ไม่สำเร็จ: {exc}\n")
    print(f"Validated {KITS} kits. Coverage report: {out / 'coverage.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
