"""Accept annotation returns against the private D-071 assignment records."""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import math
import re
from collections import defaultdict
from datetime import datetime
from itertools import pairwise
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from promptpres_shared.json_files import atomic_json, read_json
from research import field_workflow as workflow
from research import keylog_to_records, validate_labels
from research.model.d071 import _review_spans

EVENT_FIELDS = ["clip_id", "criterion", "start_s", "end_s", "label"]
# The labelling app (research/workbench) adds "unsure" (true/false): the rater heard something but was not sure it
# was a filled pause (manual V1.1 section 7). The older listen page writes the five columns only.
UNSURE_FIELDS = [*EVENT_FIELDS, "unsure"]
NO_EVENTS = "ฟังทั้งคลิปแล้วไม่พบเสียงเติม"
WORDS = {"เอ่อ", "อ่า", "อืม", "เอิ่ม", "uh", "um"}
LABEL_LIMIT = 8 * 1024 * 1024
# A browser that downloads the same name twice saves "name (1).ext"; the job name is the part before it.
BROWSER_COPY = re.compile(r"^(?P<stem>.+?) \(\d+\)(?P<ext>\.[A-Za-z0-9]+)$")
IGNORED = {"desktop.ini", "thumbs.db", ".ds_store"}
RESULT_SUFFIXES = {".json", ".jsonl", ".csv", ".zip"}
HANDOUT_INPUT = re.compile(r"^[123]_")  # 1_ตรวจป้ายร่าง_<A> · 2_ฟังเสียง_<A> · 3_ติดป้ายภาพ_<A>
STATUS_NAMES = {"received": "รับแล้ว", "waiting": "รอส่ง", "qc": "รอตรวจคุณภาพ"}


def selected_files(path):
    if path.suffix.lower() != ".zip":
        if path.stat().st_size > LABEL_LIMIT:
            raise ValueError("ไฟล์ผลติดป้ายใหญ่เกินขนาดที่รองรับ")
        yield path.name, path.read_bytes()
        return
    with ZipFile(path) as bundle:
        items = [item for item in bundle.infolist() if not item.is_dir()]
        names = [item.filename for item in items]
        if (not items or len(names) != len(set(names)) or len(items) > 500
                or any(Path(name).name != name or "/" in name or "\\" in name for name in names)
                or sum(item.file_size for item in items) > LABEL_LIMIT):
            raise ValueError("ZIP ผลติดป้ายต้องมีไฟล์ชื่อไม่ซ้ำ อยู่ที่ระดับบนสุด และมีขนาดตามที่เครื่องมือรองรับ")
        for item in items:
            yield item.filename, bundle.read(item)


def visual_records(job, text, manifest):
    data = keylog_to_records.parse_keylog(job["file"], json.loads(text))
    if data.get("manual_version") != job["manual_version"]:
        raise ValueError("รุ่นคู่มือต่างจากงานที่แจก")
    duration = data.get("media_duration_s")
    if (type(duration) not in (float, int) or not math.isfinite(duration)
            or abs(duration - job["duration"]) > 0.1 or not data.get("created_at")):
        raise ValueError("ความยาวคลิปหรือข้อมูลบันทึกไม่ตรงกับงานที่แจก")
    for points in data.get("layers", {}).values():
        times = [p.get("t") for p in points]
        if (not times or any(type(t) not in (int, float) or not math.isfinite(t) or not 0 <= t < duration
                             for t in times) or any(a >= b for a, b in pairwise(times))):
            raise ValueError("เวลาเปลี่ยนป้ายต้องเรียงและอยู่ในคลิป")
    spans = keylog_to_records.records_from_keylog(data, job["file"], manifest)
    problems = validate_labels.validate(spans, manifest)
    if problems:
        raise ValueError(str(problems[0]))
    return spans


def audio_records(job, text):
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    if reader.fieldnames not in (EVENT_FIELDS, UNSURE_FIELDS) or not rows:
        raise ValueError("ต้องใช้ CSV จากเครื่องมือติดป้ายเสียง")
    if any(row["clip_id"] != job["blind"] or row["criterion"] != "S3" or None in row for row in rows):
        raise ValueError("รหัสคลิปหรือเกณฑ์เสียงต่างจากงานที่แจก")
    if any(row.setdefault("unsure", "false") not in {"true", "false"} for row in rows):
        raise ValueError("คอลัมน์ไม่แน่ใจต้องเป็น true หรือ false")
    if len(rows) == 1 and rows[0]["start_s"] == rows[0]["end_s"] == "" and rows[0]["label"] == NO_EVENTS:
        return [rows[0] | {"clip_id": job["source"]}]
    previous = 0.0
    for row in sorted(rows, key=lambda r: float(r["start_s"])):
        start, end = float(row["start_s"]), float(row["end_s"])
        if not previous <= start < end <= job["duration"] + 0.1 or row["label"] not in WORDS:
            raise ValueError("เวลาเสียงเติมซ้อนกัน อยู่นอกคลิป หรือใช้ป้ายผิด")
        previous = end
    return [row | {"clip_id": job["source"]} for row in sorted(rows, key=lambda r: float(r["start_s"]))]


def cue_records(packet, state, job, text):
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if any(row.get("clip_id") != job["source"] or row.get("reviewer_id") != job["reviewer"] for row in rows):
        raise ValueError("รหัสเทกหรือรหัสผู้ตรวจต่างจากงานที่แจก")
    drafts = validate_labels.load_records([packet / "drafts" / f"{state['speaker_id']}_cue_draft.jsonl"])
    _review_spans(rows, drafts, job["source"], job["duration"], job["manual_version"])
    return rows


def auto_drafts_path(packet, state):
    return packet / "drafts" / f"{state['speaker_id']}_auto_draft.jsonl"


def auto_records(packet, state, job, text):
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if any(row.get("clip_id") != job["source"] or row.get("reviewer_id") != job["reviewer"] for row in rows):
        raise ValueError("รหัสเทกหรือรหัสผู้ตรวจต่างจากงานที่แจก")
    path = auto_drafts_path(packet, state)
    if not path.exists():
        raise ValueError("ยังไม่มีป้ายร่างจากตัวเสนอป้ายของผู้พูดคนนี้")
    _review_spans(rows, validate_labels.load_records([path]), job["source"], job["duration"], job["manual_version"],
                  kind="auto")
    return rows


def accepted_receipt(packet, job, state, name, data):
    path = packet.parent / "returns" / f"{name}.receipt.json"
    digest = hashlib.sha256(data).hexdigest()
    existing = workflow.read_optional(path, None)
    if existing:
        if existing["digest"] != digest or existing["job"]["sha256"] != job["sha256"]:
            raise ValueError("มีผลที่รับแล้วสำหรับงานนี้และเนื้อหาต่างกัน")
        return "duplicate"
    text = data.decode("utf-8-sig")
    if job["kind"] == "visual":
        manifest = {job["blind"]: {"masked_media_duration_s": job["duration"],
                                  "source_offset_s": 0, "source_end_s": job["duration"]}}
        records = visual_records(job, text, manifest)
    elif job["kind"] == "audio":
        records = audio_records(job, text)
    elif job["kind"] == "auto":
        records = auto_records(packet, state, job, text)
    else:
        records = cue_records(packet, state, job, text)
    path.parent.mkdir(exist_ok=True)
    atomic_json(path, {"digest": digest, "job": job, "snapshot": state["sha256"], "original": text,
                       "records": records})
    return "accepted"


def receive_items(packet: Path, items: list[tuple[str, str, bytes]]) -> list[dict]:
    """Check (shown name, job file name, content) items of one speaker and keep the valid ones as receipts."""
    with workflow.lock(packet):
        state = read_json(packet / "status.json")
        waiting = {job["file"]: job for job in workflow.load_jobs(packet)}
        released = {job["file"]: job for job in workflow.eligible_jobs(packet, accept_legacy=True)}
        output = []
        for shown, name, content in items:
            entry = {"file": shown, "job_file": name, "speaker": state["speaker_id"]}
            job = released.get(name)
            if job is None:
                message = ("เทกยังรอตรวจหรือขออัดใหม่" if name in waiting else
                           "งานนี้ไม่ใช่ของผู้พูดคนนี้ ให้ใช้ปุ่ม รับผลคืน (ทุกผู้พูด)")
                output.append(entry | {"status": "rejected", "message": message})
                continue
            try:
                status = accepted_receipt(packet, job, state, name, content)
            except (ValueError, AttributeError, TypeError, KeyError, OSError, UnicodeDecodeError) as error:
                output.append(entry | {"status": "rejected", "message": str(error)})
            else:
                output.append(entry | {"status": status})
        rebuild_outputs(packet)
    return output


def receive(packet: Path, paths: list[Path]) -> list[dict]:
    from zipfile import BadZipFile

    items, output = [], []
    for path in paths:
        try:
            items.extend((name, name, content) for name, content in selected_files(path))
        except (ValueError, OSError, BadZipFile, RuntimeError) as error:
            output.append({"file": path.name, "status": "rejected", "message": str(error)})
    return output + receive_items(packet, items)


def returned_paths(path: Path) -> list[Path]:
    """The files to read from one chosen path. In a folder (any depth) only result types count, and the hand-out
    input folders (1_…, 2_…, 3_…) are skipped, so choosing a whole rater folder does not read videos or drafts."""
    if not path.is_dir():
        return [path]
    found = []
    for item in sorted(path.rglob("*")):
        inside = item.relative_to(path).parts[:-1]
        if (item.is_file() and item.suffix.lower() in RESULT_SUFFIXES and item.name.lower() not in IGNORED
                and not item.name.startswith((".", "~$")) and not any(HANDOUT_INPUT.match(part) for part in inside)):
            found.append(item)
    return found


def gathered_files(path: Path):
    """Yield (name, content) from one file or a ZIP (folders inside allowed)."""
    if path.suffix.lower() != ".zip":
        if path.stat().st_size > LABEL_LIMIT:
            raise ValueError(f"{path.name} ใหญ่เกินขนาดไฟล์ผลติดป้าย")
        yield path.name, path.read_bytes()
        return
    with ZipFile(path) as bundle:
        items = [item for item in bundle.infolist() if not item.is_dir()
                 and PurePosixPath(item.filename).name.lower() not in IGNORED]
        names = [PurePosixPath(item.filename).name for item in items]
        if (not items or len(names) != len(set(names)) or len(items) > 500
                or sum(item.file_size for item in items) > LABEL_LIMIT):
            raise ValueError(f"{path.name}: ZIP ต้องมีไฟล์ผลชื่อไม่ซ้ำกันและขนาดตามที่เครื่องมือรองรับ")
        for item, name in zip(items, names, strict=True):
            yield name, bundle.read(item)


def receive_all(field_root: Path, paths: list[Path]) -> list[dict]:
    """D-082: take every returned file at once (the ส่งคืน folder, ZIPs, single files) and send each to the
    speaker whose job has that exact file name. The checks are the same as receive() for one speaker."""
    from zipfile import BadZipFile

    packets = workflow.current_packets(field_root)
    owner = {job["file"]: speaker for speaker, packet in packets.items() for job in workflow.load_jobs(packet)}
    by_job, output = defaultdict(list), []
    for path in [item for chosen in paths for item in returned_paths(chosen)]:
        try:  # one bad file is reported by its own name and never stops the rest
            for name, content in gathered_files(path):
                target = name
                copy = BROWSER_COPY.match(name)
                if target not in owner and copy and copy["stem"] + copy["ext"] in owner:
                    target = copy["stem"] + copy["ext"]
                if target not in owner:
                    output.append({"file": name, "status": "rejected", "message":
                                   "ชื่อไฟล์ไม่ตรงกับงานใดที่แจก ใช้ไฟล์ที่หน้าเว็บดาวน์โหลดโดยไม่เปลี่ยนชื่อ"})
                    continue
                by_job[target].append((name, content))
        except (ValueError, OSError, BadZipFile, RuntimeError) as error:
            output.append({"file": path.name, "status": "rejected", "message": str(error)})
    grouped = defaultdict(list)
    for target, copies in by_job.items():
        if len({content for _, content in copies}) > 1:  # e.g. "x.csv" and "x (1).csv" that differ: never guess
            names = " · ".join(sorted(name for name, _ in copies))
            output.append({"file": names, "job_file": target, "speaker": owner[target], "status": "rejected",
                           "message": "มีหลายไฟล์ของงานเดียวกันที่เนื้อหาต่างกัน ให้ผู้ติดป้ายเลือกไฟล์ล่าสุดไฟล์เดียวแล้วรับใหม่"})
            continue
        grouped[owner[target]].append((copies[0][0], target, copies[0][1]))
    for speaker in sorted(grouped):
        output.extend(receive_items(packets[speaker], grouped[speaker]))
    write_status(field_root, output)
    return output


def write_status(field_root: Path, last: list[dict] | None = None) -> Path:
    """Write handout/สถานะงาน.html: every handed-out job per rater, received or not, with the latest problems."""
    packets = workflow.current_packets(field_root)
    path = field_root.parent / "handout" / "สถานะงาน.html"
    kept = path.parent / "สถานะงาน_ปัญหาล่าสุด.json"  # so opening the page later still shows the last problems
    if last is None:
        last = workflow.read_optional(kept, [])
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(kept, [entry for entry in last if entry["status"] == "rejected"])
    problems = {entry.get("job_file") or entry["file"]: entry["message"]
                for entry in last if entry["status"] == "rejected"}
    loose = [entry for entry in last if entry["status"] == "rejected" and "job_file" not in entry]
    rows = defaultdict(list)
    for speaker, packet in packets.items():
        eligible = {job["file"] for job in workflow.eligible_jobs(packet, accept_legacy=True)}
        for job in workflow.eligible_jobs(packet):
            entry, _ = job_progress(packet, job, eligible)
            rows[job["reviewer"]].append((speaker, job["role"], job["file"], entry["status"], problems.get(job["file"], "")))
    parts = []
    for reviewer in workflow.LABELERS:
        jobs = sorted(rows.get(reviewer, []))
        if not jobs:
            continue
        done = sum(status == "received" for _, _, _, status, _ in jobs)
        parts.append(f"<h2>{reviewer} · รับแล้ว {done}/{len(jobs)} งาน ({round(100 * done / len(jobs))}%)</h2>"
                     "<table><tr><th>ผู้พูด</th><th>งาน</th><th>ไฟล์ที่ต้องส่ง</th><th>สถานะ</th><th>ปัญหาล่าสุด</th></tr>")
        for speaker, role, name, status, problem in jobs:
            shown = "ถูกปฏิเสธ" if problem and status != "received" else STATUS_NAMES[status]
            parts.append(f"<tr class='{status}'><td>{speaker}</td><td>{html.escape(role)}</td><td>{html.escape(name)}</td>"
                         f"<td>{shown}</td><td>{html.escape(problem)}</td></tr>")
        parts.append("</table>")
    if loose:
        parts.append("<h2>ไฟล์ที่ไม่ตรงกับงานใด</h2><ul>" + "".join(
            f"<li>{html.escape(entry['file'])} · {html.escape(entry['message'])}</li>" for entry in loose) + "</ul>")
    page = ("<!doctype html><html lang='th'><meta charset='utf-8'><title>สถานะงานติดป้าย D-071</title><style>"
            "body{font:16px system-ui,sans-serif;margin:24px;color:#182423}table{border-collapse:collapse;width:100%;"
            "margin-bottom:24px}th,td{border-bottom:1px solid #ccd;padding:6px;text-align:left}"
            ".received td:nth-child(4){color:#1f6b3a;font-weight:600}</style>"
            f"<h1>สถานะงานติดป้าย D-071</h1><p>ปรับปรุงเมื่อ {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')}"
            " · เฉพาะผู้ดูแลข้อมูล มีรหัสผู้พูด ห้ามส่งต่อ</p>" + "".join(parts) + "</html>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    return path


def job_progress(packet, job, eligible):
    receipt = workflow.read_optional(packet.parent / "returns" / f"{job['file']}.receipt.json", None)
    if receipt and receipt["job"]["sha256"] != job["sha256"]:
        receipt = None
    status = "received" if receipt else "waiting" if job["file"] in eligible else "qc"
    return job | {"status": status}, receipt


def disagreements(a, b):
    output = []
    for layer in keylog_to_records.LABELS:
        spans = [[row for row in recs if row["layer"] == layer] for recs in (a, b)]
        bounds = sorted({bound for items in spans for row in items for bound in (row["start_s"], row["end_s"])})
        for start, end in pairwise(bounds):
            midpoint = (start + end) / 2
            choices = [next((row["final_label"] for row in items
                             if row["start_s"] <= midpoint < row["end_s"]), None) for items in spans]
            if choices[0] != choices[1]:
                output.append({"layer": layer, "start_s": start, "end_s": end, "labels": choices})
    return output


def rebuild_outputs(packet):
    """Call under the speaker lock. Rebuild the views from immutable receipts."""
    state = read_json(packet / "status.json")
    jobs = workflow.load_jobs(packet)
    ready_jobs = workflow.eligible_jobs(packet, accept_legacy=True)
    eligible = {job["file"] for job in ready_jobs}
    active_jobs = workflow.eligible_jobs(packet)
    active = {job["file"] for job in active_jobs}
    clips = {r["clip_id"]: r for r in state["clips"]}
    output = packet / "workflow" / "results"
    output.mkdir(parents=True, exist_ok=True)
    progress, records = [], defaultdict(list)
    natural = defaultdict(list)
    for job in jobs:
        entry, receipt = job_progress(packet, job, eligible)
        progress.append(entry)
        if not receipt or job["file"] not in active:
            continue
        key = {"ตรวจอิสระเสียง": "audio_audit", "ตรวจอิสระมือและสายตา": "visual_audit"}.get(job["role"], job["kind"])
        if key == "cue" and job["slot"][0] == "T3":
            key = "cue_audio"
        records[key].extend(receipt["records"])
        if job["kind"] == "visual" and job["slot"][0] == "T0":
            natural[job["source"]].append((job, receipt["records"]))
    adjudication = []
    reviewed_by_owner = {job["source"] for job in jobs if job["kind"] == "auto"}
    if state["split"] == "main":
        for source, submissions in natural.items():
            # D-076: an audit pair is compared with the owner's reviewed labels, not adjudicated.
            if len(submissions) == 2 and source not in reviewed_by_owner:
                (first, a), (second, b) = submissions
                reviewers = [first["reviewer"], second["reviewer"]]
                adjudication.append({"blind_id": first["blind"], "video": str(packet / clips[source]["mp4_path"]),
                                     "reviewers": reviewers, "adjudicator": next(r for r in workflow.LABELERS if r not in reviewers),
                                     "disagreements": disagreements(a, b), "source_records": a + b})
    with TemporaryDirectory(dir=output) as temp:
        staging = Path(temp)
        for name, recs in (("independent.jsonl", records["visual"]), ("visual_audit.jsonl", records["visual_audit"]),
                           ("cue_reviewed.jsonl", records["cue"]), ("cue_reviewed_audio.jsonl", records["cue_audio"]),
                           ("auto_reviewed.jsonl", records["auto"])):
            (staging / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
        drafts = auto_drafts_path(packet, state)
        (staging / "auto_drafts.jsonl").write_text(drafts.read_text(encoding="utf-8") if drafts.exists() else "",
                                                   encoding="utf-8")
        workflow.write_csv(staging / "gt_events.csv", UNSURE_FIELDS, records["audio"])
        workflow.write_csv(staging / "gt_events_audit.csv", UNSURE_FIELDS, records["audio_audit"])
        workflow.write_csv(staging / "manifest_PRIVATE.csv", workflow.MANIFEST_FIELDS, workflow.manifest_rows(active_jobs, clips))
        visual_jobs = [job for job in active_jobs if job["slot"][0] in {"T0", "T1", "T2"}]
        workflow.write_csv(staging / "manifest_visual.csv", workflow.MANIFEST_FIELDS, workflow.manifest_rows(visual_jobs, clips))
        atomic_json(staging / "adjudication.json", adjudication)
        atomic_json(staging / "progress.json", progress)
        for path in staging.iterdir():
            path.replace(output / path.name)
    return progress
