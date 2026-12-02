"""Import a practice ZIP and report recording quality against the SC02 screening reference."""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from pandas import read_parquet

from promptpres_shared.json_files import atomic_json, read_json
from research import collector_intake as ci
from research.private_output import new_private_output
from research.screen_sc02 import LIMITS, measure_audio, table_metrics

PASS = "ผ่านเกณฑ์อ้างอิง"
LOW = "ต่ำกว่าเกณฑ์"
UNKNOWN = "ตรวจไม่ได้"

CHECKS = (
    ("ใบหน้า", "face_pct", "n2_min_face_pct", "%", False),
    ("ศีรษะพร้อมข้อมูลตา", "eyes_pct", "n2_min_eyes_pct", "%", False),
    ("ข้อมือพร้อมกัน", "wrists_pct", "n1_min_wrists_pct", "%", False),
    ("ระดับเสียง", "loudness_lufs", "audio_min_lufs", " LUFS", False),
    ("เสียงแตกจากสัญญาณล้น", "clipped_pct", "audio_max_clipped_pct", "%", True),
    ("อัตราส่วนเสียงพูดต่อเสียงพื้นหลังโดยประมาณ", "snr_db", "audio_min_snr_db", " dB", False),
)


def quality_rows(metrics: dict) -> list[tuple[str, str, str, str]]:
    rows = []
    for label, key, limit_key, unit, upper in CHECKS:
        limit = LIMITS[limit_key]
        reference = f"{'≤' if upper else '≥'} {limit:g}{unit}"
        value = metrics.get(key, math.nan)
        if math.isfinite(value):
            result = PASS if (value <= limit if upper else value >= limit) else LOW
            rows.append((label, f"{value:g}{unit}", reference, result))
        else:
            rows.append((label, "—", reference, UNKNOWN))
    return rows


def inspect_clip(out: Path, row: dict) -> tuple[dict, list[str]]:
    clip = out / row["mp4_path"]
    features = out / "features" / f"{row['clip_id']}.parquet"
    features.parent.mkdir(exist_ok=True)
    metrics: dict = {}
    notes = []
    try:
        # MediaPipe model lifetimes can crash a Windows process on a later model load.
        subprocess.run(
            [sys.executable, "-m", "research.features.video", str(clip), str(features)],
            cwd=ci.REPO, check=True, capture_output=True, encoding="utf-8", errors="replace",
        )
        table = read_parquet(features)
        metrics.update(table_metrics(table, 0.0, math.inf))
        if len(table):
            for side in ("l", "r"):
                metrics[f"{side}_wr_pct"] = 100 * float((table[f"{side}_wr_src"] > 0).mean())
        else:
            notes.append("ตัวสกัดไม่คืนแถวฟีเจอร์")
    except subprocess.CalledProcessError as exc:
        features.unlink(missing_ok=True)
        features.with_suffix(".meta.json").unlink(missing_ok=True)
        stderr = (exc.stderr or "").strip().splitlines()
        detail = f": {stderr[-1]}" if stderr else ""
        notes.append(f"สกัดฟีเจอร์ไม่ได้ (รหัสออก {exc.returncode}{detail})")
    except (OSError, RuntimeError, ValueError) as exc:
        notes.append(f"สกัดฟีเจอร์ไม่ได้ ({exc})")
    try:
        metrics.update(measure_audio(clip, 0.0, float(row["duration_s"])))
    except (OSError, ValueError, IndexError, subprocess.CalledProcessError) as exc:
        notes.append(f"วัดคุณภาพเสียงไม่ได้ ({exc})")
    return metrics, notes


def timestamp(value) -> datetime | None:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
            return parsed if parsed.tzinfo is not None else None
        except ValueError:
            pass
    return None


def camera_lines(session: dict, recorded_at: str) -> list[str]:
    started = timestamp(recorded_at)
    history = session.get("camera_history") or [session.get("camera")]
    camera, most_recent = None, None
    if started is not None:
        for snapshot in history:
            opened = timestamp(snapshot.get("opened_at")) if isinstance(snapshot, dict) else None
            if opened is not None and opened <= started and (most_recent is None or opened >= most_recent):
                camera, most_recent = snapshot, opened
    if camera is None:
        return ["- ค่าตั้งกล้องและไมค์ตอนเริ่มเทก: ไม่ระบุใน session"]
    video = camera.get("video") or {}
    audio = camera.get("audio") or {}
    return [
        (f"- ค่าตั้งกล้องตอนเริ่มเทก: {video.get('width', '?')}×{video.get('height', '?')}"
         f" · {video.get('frameRate', '?')} fps"),
        (f"- ค่าตั้งไมค์ตอนเริ่มเทก: {audio.get('channelCount', '?')} ช่อง"
         f" · echoCancellation={audio.get('echoCancellation', '?')}"
         f" · noiseSuppression={audio.get('noiseSuppression', '?')} · autoGainControl={audio.get('autoGainControl', '?')}"),
    ]


def build_report(out: Path, session: dict, expected_version: str | None) -> tuple[str, bool]:
    version = session.get("tool_version") or "ไม่ระบุ"
    version_ok = not expected_version or version == expected_version
    lines = [
        "# ผลตรวจ ZIP practice D-071",
        "",
        f"- รุ่น collector: {version}",
        f"- ตรวจเทียบรุ่นที่ระบุ: {('ตรง' if version_ok else 'ไม่ตรง')} ({expected_version})"
        if expected_version else "- ตรวจเทียบรุ่นที่ระบุ: ไม่ได้ระบุรุ่นที่ต้องการ",
        "- ค่าตัดด้านล่างอ้างอิงจากการคัด SC02 และใช้ตรวจคุณภาพเบื้องต้น",
        "- ค่าที่สกัดและค่าคุณภาพเสียงวัดจาก MP4 หลังแปลง",
        "- ให้ดูกรอบภาพและฟังเสียงเบาจากการเล่นกลับบนอุปกรณ์จริงก่อนรับรองความพร้อม",
    ]
    register = ci.read_register(out / "register.csv")
    drafts = sum(int(row["draft_records"]) for row in register.values())
    all_pass = version_ok and drafts > 0
    lines.append(f"- DRAFT_CUE รวม: {drafts} รายการ"
                 + ("" if drafts else " · ตรวจเส้นทางป้ายไม่ได้ ให้เพิ่มเทก T1–T3"))
    for clip_id, row in sorted(register.items()):
        metrics, notes = inspect_clip(out, row)
        rows = quality_rows(metrics)
        all_pass = all_pass and all(result == PASS for _, _, _, result in rows)
        lines.extend([
            "", f"## {clip_id}", "",
            *camera_lines(session, row["recorded_at"]),
            "",
            (f"MP4 {row['width']}×{row['height']} · {row['fps']} fps หลังแปลง · {row['duration_s']} วินาที"
             f" · มีแทร็กเสียง {row['audio_hz']} Hz · DRAFT_CUE {row['draft_records']} รายการ"),
            "",
            "| รายการ | ค่าที่วัด | ค่าอ้างอิง | ผล |",
            "|---|---:|---:|---|",
            *(f"| {label} | {value} | {ref} | {result} |" for label, value, ref, result in rows),
        ])
        for side, label in (("l", "ข้อมือซ้าย"), ("r", "ข้อมือขวา")):
            value = metrics.get(f"{side}_wr_pct")
            lines.append(f"| {label} | {value:.1f}% | — | ค่าประกอบ |" if value is not None
                         else f"| {label} | — | — | {UNKNOWN} |")
        lines.extend(["", *(f"- {note}" for note in notes)])
    lines.extend(["", "ผลอัตโนมัติผ่านเกณฑ์อ้างอิง" if all_pass else "ผลอัตโนมัติมีรายการที่ต้องตรวจเพิ่ม"])
    return "\n".join(lines) + "\n", all_pass


def check_practice(archive_path: Path, output: Path, expected_version: str | None = None) -> int:
    out = new_private_output(output, "hardware-test")
    session = ci.read_archive(archive_path, allow_test=True)["session"]
    if session["split"] != "practice":
        raise ValueError("accepts only ZIPs with split=practice")

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".practice-", dir=out.parent) as work:
        stage = Path(work) / "output"
        with redirect_stdout(StringIO()):
            status = ci.main([str(archive_path), "--allow-test", "--private-root", str(stage)])
        if status:
            return status
        report, all_pass = build_report(stage, session, expected_version)
        (stage / "practice_report.md").write_text(report, encoding="utf-8")
        for meta_file in (stage / "features").glob("*.meta.json"):
            meta = read_json(meta_file)
            source = Path(meta["source"]["path"]).relative_to(stage)
            meta["source"]["path"] = str(out / source)
            atomic_json(meta_file, meta)
        new_private_output(out, "hardware-test")
        stage.rename(out)

    print(f"register: {out / 'register.csv'}")
    print(report)
    return 0 if all_pass else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--out", required=True, type=Path, help="new private hardware-test directory")
    parser.add_argument("--expect-tool-version", help="exact collector version expected in session.json")
    args = parser.parse_args(argv)
    try:
        return check_practice(args.zip, args.out, args.expect_tool_version)
    except (BadZipFile, KeyError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"ตรวจ ZIP ไม่สำเร็จ: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
