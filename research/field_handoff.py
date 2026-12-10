"""Build a private, versioned handoff from a D-071 ZIP. Run from the repository root."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
import secrets
import shutil
import subprocess
import sys
from array import array
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from filelock import FileLock, Timeout

from promptpres_shared.json_files import atomic_json, read_json
from research import collector_intake as ci
from research import field_workflow as workflow

SLOTS = {(f"T{take}", rep) for take in range(4) for rep in range(1, 2 if take == 0 else 3)}
LABELERS = ("A1", "A2", "A3")
QC_CONFIG = ci.REPO / "config" / "d071-field-qc.json"
# Recorder versions that use the 45-topic bank (school topics 01-30 + senior-project archive 31-45).
ARCHIVE_TOOLS = {"promptpres-collector-v1.5", "promptpres-collector-v1.6", "promptpres-collector-v1.7"}
SCHOOL_TOPIC_BANK = "D071-school-topics-30-v1"
ARCHIVE_TOPIC_BANK = "D071-topics-45-v1"
TOPIC_IDS_BY_BANK = {
    SCHOOL_TOPIC_BANK: {f"{i:02}" for i in range(1, 31)},
    ARCHIVE_TOPIC_BANK: {f"{i:02}" for i in range(1, 46)},
}


def slot_map(data: dict) -> dict[tuple[str, int], str]:  # noqa: C901, PLR0912 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    session, slots = data["session"], {}
    reading = session.get("scenario_version") == ci.READING_SCENARIO
    archive_tool = session.get("tool_version") in ARCHIVE_TOOLS
    modern = reading or session.get("display_mode") == "extended" or session.get("tool_version") in {
        "promptpres-collector-v1.2", "promptpres-collector-v1.3", "promptpres-collector-v1.4", *ARCHIVE_TOOLS,
    }
    if (archive_tool and not reading) or reading != bool(session.get("reading_version")) or (reading and not re.fullmatch(
        r"D071-reading-v1-[a-f0-9]{12}", str(session["reading_version"])
    )):
        raise ValueError("รุ่นบทอ่านและรุ่นสถานการณ์ใน ZIP ไม่ตรงกัน")
    if modern:
        topic = session.get("topic_id")
        bank = session.get("topic_bank")
        expected_bank = ARCHIVE_TOPIC_BANK if archive_tool else SCHOOL_TOPIC_BANK
        if bank != expected_bank or not isinstance(topic, str) or topic not in TOPIC_IDS_BY_BANK[expected_bank]:
            raise ValueError("บัตรหัวข้อใน ZIP ไม่ตรงกับชุด D-071")
        plan = session.get("plan", [])
        if len(plan) != len(SLOTS) or {(p["take"], p["rep"]) for p in plan} != SLOTS:
            raise ValueError("แผนเทกใน ZIP ไม่ครบหรือมีตำแหน่งซ้ำ")
        planned = {(p["take"], p["rep"]): p["steps"] for p in plan}
    for clip, take in data["takes"].items():
        key = take["take"], int(take["rep"])
        if key in slots or key not in SLOTS or not clip.endswith(f"_{key[0]}_{int(take['nn']):02}"):
            raise ValueError(f"{clip}: ตำแหน่งเทกซ้ำหรือผิดรูปแบบ")
        slots[key] = clip
        rows = data["steps"][clip]
        for row in rows:
            if row["speaker_id"] != session["speaker_id"] or (row["take"], int(row["rep"])) != key:
                raise ValueError(f"{clip}: ชื่อคลิปและตำแหน่งใน steps.csv ไม่ตรงกัน")
        if modern:
            cues = [r for r in rows if r["kind"] == "cue"]
            actual = [(int(r["step_index"]), r["code"], r["layer"], r["variant"]) for r in cues]
            expected = [(i, s["code"], s["layer"], s["variant"]) for i, s in enumerate(planned[key], 1)]
            if actual != expected:
                raise ValueError(f"{clip}: คำสั่งที่แสดงไม่ครบตามแผน")
            if reading:
                for index, (row, step) in enumerate(zip(cues, planned[key], strict=True), 1):
                    ident = f"{topic}-{key[0]}-{key[1]}-{index}-{step['variant']}"
                    if (row.get("reading_id") != ident or step.get("reading_id") != ident
                            or not step.get("reading_th") or row.get("reading_th") != step["reading_th"]
                            or (key[0] == "T0" and (step["code"], step["variant"]) != ("READ_BASELINE", "read"))):
                        raise ValueError(f"{clip}: ข้อความหรือรหัสบทอ่านไม่ตรงกับแผน")
            for row in rows:
                request = float(row["requested_onset_s"])
                signal = row.get("signal_s")
                if not 0 <= request <= row["onset_s"] or (
                    signal and not row["onset_s"] <= float(signal) <= row["offset_s"]
                ):
                    raise ValueError(f"{clip}: เวลาขอแสดงและสัญญาณไม่เรียงตามลำดับ")
    return slots


def revisions_match(current: dict, data: dict, slots: dict) -> None:
    earlier = {(r["take"], r["rep"]): r for r in current["clips"]}
    session = data["session"]
    for field in ("split", "team_member", "topic_id", "topic_bank", "scenario_version", "reading_version", "time_scale"):
        if current.get(field) != session.get(field, 1 if field == "time_scale" else None):
            raise ValueError(f"{field}: ข้อมูลประจำผู้พูดต่างจาก ZIP ที่รับไว้")
    history = {t["clip_id"]: t for t in session["takes"]}
    for slot, before in earlier.items():
        after = slots.get(slot)
        old = before["clip_id"]
        if after == old:
            if before["webm_sha256"] != data["takes"][after]["sha256"]:
                raise ValueError(f"{after}: รหัสคลิปเดิมแต่ไฟล์ต่างกัน")
            continue
        visited = set()
        cursor = old
        while cursor != after and cursor not in visited:
            visited.add(cursor)
            entry = history.get(cursor, {})
            if (entry.get("take"), entry.get("rep")) != slot or entry.get("status") != "superseded":
                break
            successor = entry.get("replaced_by")
            if not successor or history.get(successor, {}).get("replaces") != cursor:
                break
            cursor = successor
        if not after or cursor != after:
            raise ValueError(f"{old}: ZIP ใหม่ต้องคงเทกเดิมหรือมีประวัติอัดแก้ที่เชื่อมถึงเทกใหม่")


def make_wave(source: Path, target: Path, ffmpeg: str) -> None:
    subprocess.run([ffmpeg, "-v", "error", "-i", str(source), "-map", "0:a:0", "-map_metadata", "-1",
                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(target)], check=True, capture_output=True)


def quality(packet: Path, row: dict, data: dict, args, config: dict) -> dict:  # noqa: C901, PLR0912, PLR0915 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    from wave import open as open_wave

    from pandas import read_parquet

    from research.practice_check import inspect_clip

    clip = row["clip_id"]
    findings = []

    def add(level, at, message):
        findings.append({"level": level, "t_s": round(at, 3), "message": message})

    wav = packet / "audio" / f"{clip}.wav"
    wav.parent.mkdir(exist_ok=True)
    make_wave(packet / row["mp4_path"], wav, args.ffmpeg)
    floor = 32768 * 10 ** (config["audio_floor_dbfs"] / 20)
    peak = config["audio_peak_fraction"] * 32768
    had_signal = False
    with open_wave(str(wav), "rb") as audio:
        for second in range(math.ceil(audio.getnframes() / audio.getframerate())):
            samples = array("h")
            samples.frombytes(audio.readframes(audio.getframerate()))
            if sys.byteorder != "little":
                samples.byteswap()
            if not samples:
                break
            had_signal |= max(map(abs, samples)) > floor
            if sum(abs(v) >= peak for v in samples) / len(samples) >= config["audio_clipped_sample_fraction"]:
                add("review", second, "เสียงเข้าใกล้ขีดจำกัดต่อเนื่อง เปิดฟังว่าเสียงแตกหรือไม่")
    if not had_signal:
        add("retake", 0, "สัญญาณเสียงต่ำตลอดเทก ตรวจไมค์และอัดใหม่")
    if row["width"] < config["track_min_width"] or row["height"] < config["track_min_height"]:
        add("review", 0, f"ภาพมีขนาด {row['width']} × {row['height']} ตรวจว่าเห็นตาและมือชัด")
    rows = data["steps"][clip]
    for step in rows:
        requested = step.get("requested_onset_s")
        if requested and (step["onset_s"] - float(requested)) * 1000 > config["cue_ack_ms"]:
            add("review", step["onset_s"], "จอผู้พูดยืนยันคำสั่งช้า ตรวจความต่อเนื่องก่อนใช้ช่วงนี้")
    if not rows[0].get("requested_onset_s"):
        add("info", 0, "เครื่องอัดรุ่นเดิม มีเวลาจากจอผู้คุม")
    if row["take"] == "T0" and row["time_scale"] == 1 and rows[-1]["offset_s"] - rows[-1]["onset_s"] < 119.8:
        add("review", 0, "ช่วงเล่าเรื่องสั้นกว่า 2 นาที")
    for marker in data["markers"]:
        if marker["clip_id"] == clip:
            add("review", float(marker["t_s"]), "จุดที่ผู้คุมให้เปิดตรวจ " + marker["note"])
    metrics, notes = inspect_clip(packet, row)
    for note in notes:
        add("review", 0, note)
    feature_file = packet / "features" / f"{clip}.parquet"
    if feature_file.exists():
        table = read_parquet(feature_file, columns=["t_s", "face_ok", "l_wr_src", "r_wr_src", "dup_frame"])
        if table.empty:
            add("review", 0, "ตัวสกัดภาพไม่คืนข้อมูล")
        for step in (r for r in rows if r["kind"] == "cue"):
            start, end = step["onset_s"], step["offset_s"]
            window = table[(table.t_s >= start) & (table.t_s < end)]
            if window.empty:
                continue
            if window.dup_frame.all():
                add("review", start, "ตัวสกัดได้ภาพซ้ำตลอดช่วงคำสั่ง")
            if step["code"] in {"NATURAL", "READ_BASELINE", "CAMERA_REGION"} and not window.face_ok.any():
                add("review", start, "ไม่พบใบหน้าในช่วงนี้ เปิดดูกรอบและแสง")
            if step["code"] in {"GESTURE", "REST_OR_HOLD"} and not ((window.l_wr_src > 0) | (window.r_wr_src > 0)).any():
                add("review", start, "ไม่พบข้อมือทั้งช่วง เปิดดูการบังมือและกรอบ")
    return {"clip_id": clip, "findings": sorted(findings, key=lambda f: f["t_s"]),
            "metrics": {key: value for key, value in metrics.items() if math.isfinite(value)}}


def report(packet: Path, state: dict, register: list[dict], qc: list[dict]) -> None:
    esc = html.escape
    clip_info = {r["clip_id"]: r for r in register}
    parts = [f"""<!doctype html><html lang="th"><meta charset="utf-8"><title>D-071 · ตรวจคุณภาพ</title>
<style>body{{font:1rem system-ui;max-width:72rem;margin:2rem auto;padding:0 1rem;color:#193151}}section{{padding:1rem 0;border-top:1px solid #aabacc}}li{{margin:.4rem 0}}a{{color:#054a94}}</style>
<h1>ตรวจคุณภาพ {esc(state['speaker_id'])}</h1>
<p>{esc(state['status_th'])} · {len(register)} เทกที่รับ · {esc(state['split'])}</p>
<p>เปิดดูภาพหรือฟังเสียงตรงเวลาที่ระบุ แล้วตัดสินใจว่าต้องอัดแก้หรือพร้อมแจกงาน</p>
<p><a href="register.csv">ทะเบียนคลิป</a> · <a href="qc.json">รายละเอียดผลตรวจ</a></p>"""]
    if state["missing_slots"]:
        parts.append("<p>เทกที่ยังขาด " + ", ".join(state["missing_slots"]) + "</p>")
    if state.get("reading_version"):
        parts.append(f"<p>เรื่อง {esc(state['topic_id'])} · {esc(state['reading_version'])}</p>")
    if (packet / "kits").exists():
        links = [f'<a href="kits/{name}/tasks.csv">{name}</a>' for name in LABELERS
                 if (packet / "kits" / name / "tasks.csv").exists()]
        parts.append("<p>งานติดป้ายอิสระ " + " · ".join(links) + "</p>")
        links = [f'<a href="cue_review/{name}/tasks.csv">{name}</a>' for name in LABELERS
                 if (packet / "cue_review" / name / "tasks.csv").exists()]
        parts.append("<p>งานตรวจป้ายร่าง " + " · ".join(links) + "</p>")
    for item in qc:
        clip = item["clip_id"]
        info = clip_info[clip]
        media = esc(info["mp4_path"])
        mode = {"read_baseline": "อ่านปกติ", "read_cued": "อ่านตามคำสั่ง"}.get(info.get("speech_mode"), "")
        parts.append(f'<section><h2><a href="{media}">{esc(clip)}</a></h2><p>{mode}</p>')
        if item["findings"]:
            parts.append("<ul>")
            for finding in item["findings"]:
                at = finding["t_s"]
                parts.append(f'<li><a href="{media}#t={at:.3f}">{at:.3f} วิ</a> · {esc(finding["message"])}</li>')
            parts.append("</ul>")
        else:
            parts.append("<p>ตรวจอัตโนมัติแล้ว ไม่พบเหตุให้เปิดดูเพิ่ม</p>")
        parts.append("</section>")
    (packet / "ตรวจคุณภาพ.html").write_text("\n".join(parts) + "</html>\n", encoding="utf-8")


def build(archive: Path, root: Path, args) -> Path:
    digest = ci.file_sha256(archive)
    data = ci.read_archive(archive, args.demo)
    session, slots = data["session"], slot_map(data)
    demo = args.demo or float(session.get("time_scale", 1)) != 1
    folder = "field_demo" if demo else "field"
    if session.get("scenario_version") == ci.READING_SCENARIO:
        folder += "_reading"
    speaker = root / folder / session["speaker_id"]
    speaker.mkdir(parents=True, exist_ok=True)
    with FileLock(str(speaker / ".import.lock"), timeout=1):
        return build_snapshot(archive, speaker, data, slots, digest, demo, args)


def qc_input(data, clip, config):
    inputs = [data["takes"][clip]["sha256"], data["steps"][clip],
              [marker for marker in data["markers"] if marker["clip_id"] == clip], config]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def copy_clip_artifacts(previous, path, row):
    clip = row["clip_id"]
    for name in (row["mp4_path"], f"audio/{clip}.wav", f"features/{clip}.parquet", f"features/{clip}.meta.json"):
        source = previous / name
        if source.is_file():
            dest = path / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)


def build_snapshot(archive, speaker, data, slots, digest, demo, args) -> Path:  # noqa: C901, PLR0912, PLR0915 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    from research.field_returns import rebuild_outputs

    session = data["session"]
    final = speaker / digest
    current_file = speaker / "current.json"
    current = json.loads(current_file.read_text(encoding="utf-8")) if current_file.exists() else None
    if final.exists():
        previous_release = json.loads((final / "status.json").read_text(encoding="utf-8"))
        repair_feature_paths(final, previous_release["clips"])
        workflow.refresh(final, args.ffmpeg)
        rebuild_outputs(final)
        if previous_release["previous_sha256"] == (current["sha256"] if current else None):
            atomic_json(current_file, previous_release)
        return final
    if current:
        revisions_match(current, data, slots)
    config = json.loads(QC_CONFIG.read_text(encoding="utf-8"))
    secret = speaker / ".blind-key"
    if not secret.exists():
        secret.write_text(secrets.token_hex(32), encoding="utf-8")
    with TemporaryDirectory(dir=speaker, prefix=".processing-") as tmp:
        path = Path(tmp) / "packet"
        path.mkdir()
        shutil.copyfile(archive, path / "original.zip")
        if ci.file_sha256(path / "original.zip") != digest:
            raise ValueError("ZIP ถูกแก้ระหว่างนำเข้า กรุณาเลือกไฟล์ที่ส่งออกเสร็จแล้ว")
        previous = speaker / current["sha256"] if current else None
        old_qc = {r["clip_id"]: r for r in read_json(previous / "qc.json")} if previous else {}
        if previous and any("input_sha256" not in item for item in old_qc.values()):
            legacy_data = ci.read_archive(previous / "original.zip", demo)
            for clip, item in old_qc.items():
                item.setdefault("input_sha256", qc_input(legacy_data, clip, config))
        input_keys = {clip: qc_input(data, clip, config) for clip in data["takes"]}
        reused = {row["clip_id"]: row for row in current["clips"]
                  if row["clip_id"] in input_keys
                  and old_qc[row["clip_id"]].get("input_sha256") == input_keys[row["clip_id"]]} if current else {}
        for row in reused.values():
            copy_clip_artifacts(previous, path, row)
        with redirect_stdout(sys.stderr):
            register = ci.intake(data | {"path": path / "original.zip"}, path, reused, args)
        register = sorted([*register, *reused.values()], key=lambda row: row["clip_id"])
        draft_file = path / "drafts" / f"{session['speaker_id']}_cue_draft.jsonl"
        prior_drafts = previous / draft_file.relative_to(path) if previous else None
        if prior_drafts and prior_drafts.exists():
            reused_drafts = [r for r in ci_records(prior_drafts) if r["clip_id"] in reused]
            if reused_drafts:
                draft_file.parent.mkdir(exist_ok=True)
                with draft_file.open("a", encoding="utf-8") as handle:
                    handle.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in reused_drafts)
        for row in register:
            row["zip_name"] = archive.name
        workflow.write_csv(path / "register.csv", ci.REGISTER_COLUMNS, register)
        qc = []
        for i, row in enumerate(register, 1):
            clip = row["clip_id"]
            if clip in reused:
                qc.append(old_qc[clip])
            else:
                print(f"ตรวจภาพและเสียง {i}/{len(register)} · {clip}", file=sys.stderr, flush=True)
                qc.append(quality(path, row, data, args, config) | {"input_sha256": input_keys[clip]})
            meta = path / "features" / f"{clip}.meta.json"
            if meta.is_file():
                value = read_json(meta)
                value["source"]["path"] = str((final / row["mp4_path"]).resolve())
                atomic_json(meta, value)
        practice = session["split"] == "practice"
        levels = {f["level"] for clip in qc for f in clip["findings"]}
        hold = set(slots) != SLOTS or "retake" in levels or (session["split"] == "main" and session["team_member"])
        flag = "demo" if demo else "practice" if practice else "hold" if hold else "review" if "review" in levels else "ready"
        description = {
            "demo": "ชุดทดสอบจำลอง",
            "practice": "ตรวจอุปกรณ์",
            "ready": "คลิปครบและจัดชุดติดป้ายแล้ว",
            "review": "คลิปครบ มีจุดที่ต้องเปิดตรวจในโปรแกรมรับไฟล์",
            "hold": "พักงานไว้ก่อน ตรวจผลและอัดเพิ่มหรืออัดแก้",
        }[flag]
        state = {key: session.get(key, 1 if key == "time_scale" else None) for key in
                 ("speaker_id", "split", "team_member", "topic_id", "topic_bank", "scenario_version",
                  "reading_version", "time_scale")}
        state |= {"sha256": digest, "previous_sha256": current["sha256"] if current else None,
                  "status": flag, "status_th": description, "clips": register,
                  "missing_slots": [f"{take}-{rep}" for take, rep in sorted(SLOTS - slots.keys())] if not practice else []}
        atomic_json(path / "qc.json", qc)
        atomic_json(path / "status.json", state)
        workflow.copy_decisions(previous, path, reused)
        report(path, state, register, qc)
        path.rename(final)
    workflow.refresh(final, args.ffmpeg)
    rebuild_outputs(final)
    atomic_json(current_file, state)
    return final


def ci_records(path):
    return (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def repair_feature_paths(packet, rows):
    for row in rows:
        meta = packet / "features" / f"{row['clip_id']}.meta.json"
        if not meta.is_file():
            continue
        value = read_json(meta)
        source = value.get("source", {})
        expected = (packet / row["mp4_path"]).resolve()
        if (source.get("sha256") == row["mp4_sha256"] and source.get("path") != str(expected)
                and ci.file_sha256(expected) == row["mp4_sha256"]):
            source["path"] = str(expected)
            atomic_json(meta, value)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--pick", action="store_true", help="open the offline intake and annotations console")
    parser.add_argument("--private-root", type=Path, default=ci.DEFAULT_ROOT)
    parser.add_argument("--demo", action="store_true", help="allow simulated ZIP and route it to field_demo")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args(argv)
    args.drop_s = ci.DROP_S
    if ci.inside_repo(args.private_root):
        parser.error("โฟลเดอร์ผลตรวจต้องอยู่นอก Git")
    try:
        if not shutil.which(args.ffmpeg) or not shutil.which(args.ffprobe):
            raise ValueError("ต้องมี FFmpeg และ FFprobe บน PATH ของเครื่องรับไฟล์")
        if args.pick:
            from research.field_console import run_console

            return run_console(args)
        if not args.archive:
            parser.error("เลือก ZIP หรือใช้ --pick")
        result = build(args.archive, args.private_root, args)
    except (ValueError, OSError, Timeout, BadZipFile, KeyError, TypeError, subprocess.CalledProcessError) as error:
        detail = error.stderr if isinstance(error, subprocess.CalledProcessError) else None
        if isinstance(detail, bytes):
            detail = detail.decode(errors="replace")
        print(f"รับ ZIP ไม่สำเร็จ: {detail or error}", file=sys.stderr)
        return 1
    destination = result / "ตรวจคุณภาพ.html"
    print(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
