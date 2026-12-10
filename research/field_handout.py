"""D-082: gather every rater's D-071 work from all speakers into one folder per rater, for USB hand-out.

    python -m research.field_handout --private-root <Data/Research_Private/D071> [--ffmpeg ffmpeg]

Each speaker's latest kit is published first (workflow.refresh, under the speaker lock), so the hand-out is
exactly what the returns check expects. Output: <private root>/handout/<date>/<A1|A2|A3>/ with

    1_ตรวจป้ายร่าง_<A>/   <clip>.mp4 + <clip>.jsonl of every draft review (cue and auto)
    2_ฟังเสียง_<A>/        <blind>.wav of every listen job
    3_ติดป้ายภาพ_<A>/      ชุดNN/ (one blind visual kit per speaker, numbered, no speaker code)
    ส่งคืน/               empty: the app saves every result here
    ข้อมูลงาน.json         the rater's job list (task, media, drafts, result file name, set and position, duration)
    เริ่มที่นี่.html        the labelling app (research/workbench/index.html): pick this folder once, then it opens
                          each job in turn, explains every label from manual V1.1 and saves results into ส่งคืน

Every copied file is checked by SHA-256 against its kit, and every handed-out job must have its media in the
folder. A draft review whose draft file is missing or empty (e.g. a speaker the proposer has not drafted yet) is held
back and listed, so it never blocks the other raters. An earlier hand-out is never overwritten: a second run on the
same day gets a new folder name. The set-to-speaker list goes beside the day folder, not in it
(handout/ชุดงาน_PRIVATE_<day>.csv), so copying a day folder cannot carry it.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from research import field_returns
from research import field_workflow as workflow

REVIEW, LISTEN, VISUAL, RETURN = "1_ตรวจป้ายร่าง", "2_ฟังเสียง", "3_ติดป้ายภาพ", "ส่งคืน"
APP = Path(__file__).resolve().parent / "workbench" / "index.html"
INFO, INFO_FORMAT, DUE = "ข้อมูลงาน.json", "promptpres-handout-v1", "17 ธ.ค."
TASK = {"auto": "review", "cue": "review", "audio": "listen", "visual": "visual"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def copy_checked(source: Path, target: Path) -> str:
    if target.exists():
        raise ValueError(f"ชื่อไฟล์ซ้ำในชุดแจกงาน: {target.name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    expected, copied = sha256(source), sha256(target)
    if expected != copied:
        raise OSError(f"คัดลอก {target.name} ไม่ครบ (SHA-256 ไม่ตรง)")
    return copied


def free_name(root: Path, day: str) -> Path:
    target, n = root / day, 2
    while target.exists():
        target, n = root / f"{day}_{n}", n + 1
    return target


def job_list(reviewer: str, jobs: list[dict], sets: dict, positions: dict) -> list[dict]:
    """What the app needs per job, in working order. Blind jobs carry their blind code only: no speaker, no take."""
    out = []
    for job in jobs:
        task = TASK[job["kind"]]
        item = {"task": task, "result": job["file"], "duration": job["duration"]}
        if task == "review":
            folder = f"{REVIEW}_{reviewer}"
            item |= {"id": job["source"], "draft": job["kind"], "media": f"{folder}/{job['source']}.mp4",
                     "drafts": f"{folder}/{job['source']}.jsonl"}
        elif task == "listen":
            item |= {"id": job["blind"], "media": f"{LISTEN}_{reviewer}/{job['blind']}.wav"}
        else:
            name = sets[(reviewer, job["blind"])]
            item |= {"id": job["blind"], "media": f"{VISUAL}_{reviewer}/{name}/clips/{job['blind']}.mp4", "set": name,
                     "position": positions[(reviewer, job["blind"])]}
        out.append(item)
    # Agreed working order: machine drafts first (the owner's own clips), then drafts from the prompts,
    # then visual labelling, then listening last.
    order = {("review", "auto"): 0, ("review", "cue"): 1, ("visual", None): 2, ("listen", None): 3}
    return sorted(out, key=lambda item: (order[(item["task"], item.get("draft"))], item.get("set", ""),
                                         item.get("position", 0), item["id"]))


def build(private_root: Path, ffmpeg: str, *, day: str | None = None) -> dict:  # noqa: C901, PLR0912, PLR0915 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    field_root = private_root / "field_reading"
    packets = workflow.current_packets(field_root)
    if not packets:
        raise ValueError("ไม่พบงานของผู้พูดในโฟลเดอร์ field_reading")
    handout = private_root / "handout"
    handout.mkdir(exist_ok=True)
    target = free_name(handout, day or datetime.now().astimezone().date().isoformat())
    private_list = handout / f"ชุดงาน_PRIVATE_{target.name}.csv"
    if private_list.exists():
        raise ValueError(f"มีไฟล์ {private_list.name} อยู่แล้ว")
    jobs_by, held = defaultdict(list), []
    sets, positions, set_rows, files = {}, {}, [], 0
    with TemporaryDirectory(dir=handout) as temp:
        stage = Path(temp) / target.name
        for speaker, packet in packets.items():
            with workflow.lock(packet):
                release = workflow.refresh(packet, ffmpeg)
                jobs = workflow.eligible_jobs(packet)
            if release is None:
                continue
            for job in jobs:
                jobs_by[job["reviewer"]].append(job | {"speaker": speaker})
            for reviewer in workflow.LABELERS:
                rater = stage / reviewer
                for group in ("cue_review", "auto_review"):
                    kit = release / group / reviewer
                    for item in sorted(kit.glob("*")) if kit.is_dir() else []:
                        if item.suffix in (".mp4", ".jsonl"):
                            copy_checked(item, rater / f"{REVIEW}_{reviewer}" / item.name)
                            files += 1
                kit = release / "kits" / reviewer
                for item in sorted((kit / "audio").glob("*.wav")) if (kit / "audio").is_dir() else []:
                    copy_checked(item, rater / f"{LISTEN}_{reviewer}" / item.name)
                    files += 1
                clips = sorted((kit / "clips").glob("*.mp4")) if (kit / "clips").is_dir() else []
                if clips:
                    number = 1 + len({row["set"] for row in set_rows if row["rater"] == reviewer})
                    name = f"ชุด{number:02d}"
                    folder = rater / f"{VISUAL}_{reviewer}" / name
                    order = folder / f"{reviewer}_order_and_time.csv"
                    copy_checked(kit / f"{reviewer}_order_and_time.csv", order)
                    with order.open(encoding="utf-8-sig", newline="") as file:
                        for row in csv.DictReader(file):
                            positions[(reviewer, row["คลิป"])] = int(row["ลำดับ"])
                    for item in clips:
                        digest = copy_checked(item, folder / "clips" / item.name)
                        sets[(reviewer, item.stem)] = name
                        set_rows.append({"rater": reviewer, "set": name, "speaker": speaker, "blind": item.stem,
                                         "sha256": digest})
                        files += 1
        counts = {}
        for reviewer, jobs in sorted(jobs_by.items()):
            rater = stage / reviewer
            # A draft review needs drafts to review: hold back the clip (and its video) when the file is missing or empty.
            kept = []
            for job in jobs:
                drafts = rater / f"{REVIEW}_{reviewer}" / f"{job['source']}.jsonl"
                if job["kind"] in ("cue", "auto") and (not drafts.is_file() or not drafts.read_text(encoding="utf-8").strip()):
                    for path in (drafts, drafts.with_suffix(".mp4")):
                        if path.is_file():
                            path.unlink()
                            files -= 1
                    held.append({"rater": reviewer, "speaker": job["speaker"], "file": job["file"],
                                 "reason": "ยังไม่มีป้ายร่างของคลิปนี้"})
                    continue
                kept.append(job)
            jobs_by[reviewer] = jobs = kept
            # Every handed-out job must have its media (and drafts) in this rater's folder.
            for job in jobs:
                needed = {"cue": [f"{REVIEW}_{reviewer}/{job['source']}.mp4", f"{REVIEW}_{reviewer}/{job['source']}.jsonl"],
                          "auto": [f"{REVIEW}_{reviewer}/{job['source']}.mp4", f"{REVIEW}_{reviewer}/{job['source']}.jsonl"],
                          "audio": [f"{LISTEN}_{reviewer}/{job['blind']}.wav"],
                          "visual": [f"{VISUAL}_{reviewer}/{sets.get((reviewer, job['blind']), '?')}/clips/{job['blind']}.mp4"]}[job["kind"]]
                missing = [path for path in needed if not (rater / path).is_file()]
                if missing:
                    raise ValueError(f"{reviewer}: งาน {job['file']} ขาดไฟล์ {', '.join(missing)}")
            (rater / RETURN).mkdir(parents=True)  # the rater folder is new when nothing was copied
            copy_checked(APP, rater / "เริ่มที่นี่.html")
            info = {"format": INFO_FORMAT, "rater": reviewer, "manual_version": jobs[0]["manual_version"] if jobs else None,
                    "due": DUE, "jobs": job_list(reviewer, jobs, sets, positions)}
            if len({job["manual_version"] for job in jobs}) > 1:
                raise ValueError(f"{reviewer}: งานใช้คู่มือต่างรุ่นกัน")
            (rater / INFO).write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
            counts[reviewer] = len(jobs)
        Path(stage).rename(target)
    workflow.write_csv(private_list, ["rater", "set", "speaker", "blind", "sha256"], set_rows)
    total = {speaker: len(workflow.load_jobs(packet)) for speaker, packet in packets.items()}
    try:  # the hand-out exists now; a status page problem must not hide that
        status_page = field_returns.write_status(field_root)
    except (OSError, ValueError, KeyError) as error:
        status_page = f"เขียนหน้าสถานะไม่ได้: {error}"
    return {"folder": target, "jobs": counts, "files": files, "all_jobs": sum(total.values()), "held": held,
            "private_list": private_list, "speakers": len(packets), "status": status_page}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--private-root", type=Path, required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args(argv)
    result = build(args.private_root, args.ffmpeg)
    print(f"ชุดแจกงาน: {result['folder']}")
    print(f"ผู้พูด {result['speakers']} คน · ไฟล์ {result['files']} · งาน "
          + " · ".join(f"{who} {n}" for who, n in result["jobs"].items())
          + f" · รวม {sum(result['jobs'].values())}/{result['all_jobs']}")
    for item in result["held"]:
        print(f"ยังไม่แจก: {item['rater']} {item['file']} · {item['reason']}")
    print(f"รายการชุดภาพ (ห้ามแจก): {result['private_list']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
