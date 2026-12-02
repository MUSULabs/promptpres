"""Accept annotation returns against the private D-071 assignment records."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from promptpres_shared.json_files import atomic_json, read_json
from research import field_workflow as workflow
from research import keylog_to_records, validate_labels
from research.model.d071 import _review_spans

EVENT_FIELDS = ["clip_id", "criterion", "start_s", "end_s", "label"]
NO_EVENTS = "ฟังทั้งคลิปแล้วไม่พบเสียงเติม"
WORDS = {"เอ่อ", "อ่า", "อืม", "เอิ่ม", "uh", "um"}
LABEL_LIMIT = 8 * 1024 * 1024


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
    if reader.fieldnames != EVENT_FIELDS or not rows:
        raise ValueError("ต้องใช้ CSV จากเครื่องมือติดป้ายเสียง")
    if any(row["clip_id"] != job["blind"] or row["criterion"] != "S3" or None in row for row in rows):
        raise ValueError("รหัสคลิปหรือเกณฑ์เสียงต่างจากงานที่แจก")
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


def receive(packet: Path, paths: list[Path]) -> list[dict]:
    from zipfile import BadZipFile

    with workflow.lock(packet):
        state = read_json(packet / "status.json")
        waiting = {job["file"]: job for job in workflow.load_jobs(packet)}
        released = {job["file"]: job for job in workflow.eligible_jobs(packet, accept_legacy=True)}
        output = []
        for path in paths:
            try:
                for name, content in selected_files(path):
                    job = released.get(name)
                    if job is None:
                        message = ("เทกยังรอตรวจหรือขออัดใหม่" if name in waiting else
                                   "งานไม่ตรงกับชุดนี้ ตรวจผู้ติดป้ายและเลือกเวอร์ชัน ZIP ที่แจกจริง")
                        output.append({"file": name, "status": "rejected", "message": message})
                        continue
                    try:
                        status = accepted_receipt(packet, job, state, name, content)
                    except (ValueError, AttributeError, TypeError, KeyError, OSError) as error:
                        output.append({"file": name, "status": "rejected", "message": str(error)})
                    else:
                        output.append({"file": name, "status": status})
            except (ValueError, OSError, BadZipFile, RuntimeError) as error:
                output.append({"file": path.name, "status": "rejected", "message": str(error)})
        rebuild_outputs(packet)
    return output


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
        workflow.write_csv(staging / "gt_events.csv", EVENT_FIELDS, records["audio"])
        workflow.write_csv(staging / "gt_events_audit.csv", EVENT_FIELDS, records["audio_audit"])
        workflow.write_csv(staging / "manifest_PRIVATE.csv", workflow.MANIFEST_FIELDS, workflow.manifest_rows(active_jobs, clips))
        visual_jobs = [job for job in active_jobs if job["slot"][0] in {"T0", "T1", "T2"}]
        workflow.write_csv(staging / "manifest_visual.csv", workflow.MANIFEST_FIELDS, workflow.manifest_rows(visual_jobs, clips))
        atomic_json(staging / "adjudication.json", adjudication)
        atomic_json(staging / "progress.json", progress)
        for path in staging.iterdir():
            path.replace(output / path.name)
    return progress
