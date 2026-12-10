"""Quality decisions and immutable versions of the D-071 annotation kits."""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from filelock import FileLock

from promptpres_shared.json_files import atomic_json, read_json
from research.collector_intake import REPO
from research.elan_to_records import DEFAULT_MANUAL

LABELERS = ("A1", "A2", "A3")
SLOT_ORDER = (("T0", 1), ("T1", 1), ("T2", 1), ("T3", 1), ("T1", 2), ("T2", 2), ("T3", 2))
ROLES = {
    "มือและสายตา": "visual", "ตรวจอิสระมือและสายตา": "visual",
    "เสียง": "audio", "ตรวจอิสระเสียง": "audio", "ตรวจป้ายร่าง": "cue",
    "ตรวจป้ายร่างอัตโนมัติ": "auto",
}
# D-076: the owner (A1) reviews the frozen auto-labeller drafts of every main T0 take; A2 and A3 label the
# T0 of every fifth speaker in recording order (3, 8, 13, ...) independently, without seeing those drafts.
AUTO_REVIEWER = "A1"


def is_audit_speaker(speaker_id: str) -> bool:
    return int(speaker_id[1:]) % 5 == 3
MANIFEST_FIELDS = ["blind_id", "source_clip_id", "participant_id", "is_team_member",
                   "source_offset_s", "source_end_s", "masked_media_duration_s", "mp4_sha256", "webm_sha256", "speech_mode"]


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, columns)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def read_optional(path: Path, default):
    return read_json(path) if path.exists() else default


def lock(packet: Path):
    return FileLock(str(packet.parent / ".import.lock"), timeout=5)


def make_job(role, reviewer, clip, blind, *, legacy=False):
    kind, source = ROLES[role], clip["clip_id"]
    name = {"visual": f"{reviewer}_{blind}.json", "audio": f"{blind}_{reviewer}_gt_events.csv",
            "cue": f"{source}_{reviewer}_cue_reviewed.jsonl", "auto": f"{source}_{reviewer}_auto_reviewed.jsonl"}[kind]
    return {"file": name, "kind": kind, "reviewer": reviewer, "role": role, "source": source, "blind": blind,
            "slot": [clip["take"], int(clip["rep"])], "duration": float(clip["duration_s"]),
            "sha256": clip["webm_sha256"], "manual_version": DEFAULT_MANUAL, "legacy": legacy}


def legacy_jobs(packet, clips, blind_map):
    by_source = {clip["clip_id"]: clip for clip in clips}
    by_blind = {row["blind_id"]: row["clip_id"] for row in blind_map.values()}
    jobs = []
    for reviewer in LABELERS:
        for folder in ("kits", "cue_review"):
            tasks = packet / folder / reviewer / "tasks.csv"
            if not tasks.exists():
                continue
            for row in read_csv(tasks):
                role, media_id = row["งาน"], row["คลิป"]
                source = media_id if role == "ตรวจป้ายร่าง" else by_blind[media_id]
                jobs.append(make_job(role, reviewer, by_source[source], blind_map[source]["blind_id"], legacy=True))
    return jobs


def plan_jobs(packet, state, *, inherit=True):  # noqa: C901 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    previous = state["previous_sha256"] if inherit else None
    earlier = packet.parent / previous if previous else None
    old_jobs = []
    if earlier:
        old_jobs = load_jobs(earlier)
    legacy_map_path = packet / "blind_map_PRIVATE.csv"
    legacy_map = {r["clip_id"]: r for r in read_csv(legacy_map_path)} if legacy_map_path.exists() else {}
    legacy = legacy_jobs(packet, state["clips"], legacy_map)
    by_slot = defaultdict(list)
    for job in old_jobs:
        by_slot[tuple(job["slot"])].append(job)
    if state["split"] == "practice" or state["split"] == "main" and state["team_member"]:
        return []
    secret = (packet.parent / ".blind-key").read_text(encoding="utf-8")
    speaker_no = int(state["speaker_id"][1:])
    audit_slots = sorted(SLOT_ORDER[1:], key=lambda slot: hashlib.sha256(f"{secret}|{slot}".encode()).digest())
    audit_slots = set(audit_slots[:2 if speaker_no % 5 == 0 else 1])
    jobs = []
    for clip in state["clips"]:
        source, take = clip["clip_id"], clip["take"]
        slot = take, int(clip["rep"])
        blind = "D071-" + hashlib.sha256((secret + source + clip["webm_sha256"]).encode()).hexdigest()[:12].upper()
        exact_legacy = [job for job in legacy if job["source"] == source]
        if exact_legacy:
            jobs.extend(exact_legacy)
            continue
        earlier_roles = by_slot[slot]
        if earlier_roles:
            jobs.extend(make_job(job["role"], job["reviewer"], clip, blind) | {
                "legacy": job["legacy"] and job["source"] == source and job["sha256"] == clip["webm_sha256"]
            } for job in earlier_roles)
            continue
        index = SLOT_ORDER.index(slot)
        primary, second, third = [LABELERS[(speaker_no + index + k) % len(LABELERS)] for k in range(3)]
        if take == "T0" and state["split"] == "pilot":
            roles = [("มือและสายตา", rater) for rater in LABELERS] + [("เสียง", primary)]
        elif take == "T0":
            raters = [r for r in LABELERS if r != AUTO_REVIEWER] if is_audit_speaker(state["speaker_id"]) else []
            roles = [("ตรวจป้ายร่างอัตโนมัติ", AUTO_REVIEWER), *[("มือและสายตา", r) for r in raters],
                     ("เสียง", primary)]
        elif take == "T3":
            # D-081: no cue review on T3, whose cue-review result fed no analysis; the S3 truth is the blind listen.
            roles = [("เสียง", second)]
            if slot in audit_slots:
                roles.append(("ตรวจอิสระเสียง", third))
        else:
            roles = [("ตรวจป้ายร่าง", primary)]
            if slot in audit_slots:
                roles.append(("ตรวจอิสระมือและสายตา", second))
        jobs.extend(make_job(role, reviewer, clip, blind) for role, reviewer in roles)
    return jobs


def load_jobs(packet: Path) -> list[dict]:
    path = packet / "workflow" / "jobs.json"
    if path.exists():
        return read_json(path)
    jobs = plan_jobs(packet, read_json(packet / "status.json"))
    path.parent.mkdir(exist_ok=True)
    atomic_json(path, jobs)
    return jobs


def restamp(packet: Path, ffmpeg: str) -> Path | None:
    """Re-plan a speaker's jobs under the current manual and D-076 roles, only while nothing has been returned.

    Earlier releases are kept, moved aside, so no kit that was already handed out disappears."""
    with lock(packet):
        returns = packet.parent / "returns"
        if any(returns.glob("*.receipt.json")) or any((packet / folder).exists() for folder in ("kits", "cue_review")):
            raise ValueError("มีผลติดป้ายส่งคืนหรืองานรุ่นเก่าแล้ว จึงสร้างงานใหม่ไม่ได้")
        workflow = packet / "workflow"
        workflow.mkdir(exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        for name in ("jobs.json", "releases"):
            if (workflow / name).exists():
                (workflow / f"superseded_{stamp}").mkdir(exist_ok=True)
                (workflow / name).rename(workflow / f"superseded_{stamp}" / name)
        atomic_json(workflow / "jobs.json", plan_jobs(packet, read_json(packet / "status.json"), inherit=False))
        return refresh(packet, ffmpeg)


def clip_states(packet: Path, state=None) -> list[dict]:
    state = state or read_json(packet / "status.json")
    checks = {row["clip_id"]: row for row in read_json(packet / "qc.json")}
    decisions = read_optional(packet / "workflow" / "decisions.json", {})
    rows = []
    for clip in state["clips"]:
        clip_id = clip["clip_id"]
        levels = {item["level"] for item in checks[clip_id]["findings"]}
        decision = decisions.get(clip_id, {})
        selected = decision.get("action")
        status = "retake" if "retake" in levels or selected == "retake" else (
            "review" if "review" in levels and selected != "use" else "ready"
        )
        rows.append(clip | {"qc_status": status, "decision": decision, "findings": checks[clip_id]["findings"]})
    return rows


def copy_decisions(previous, stage, unchanged):
    if previous is None:
        return
    old = read_optional(previous / "workflow" / "decisions.json", {})
    kept = {clip: value for clip, value in old.items() if clip in unchanged}
    if kept:
        (stage / "workflow").mkdir(exist_ok=True)
        atomic_json(stage / "workflow" / "decisions.json", kept)


def decide(packet: Path, clip: str, action: str, reason: str, ffmpeg: str) -> Path | None:
    with lock(packet):
        row = next((r for r in clip_states(packet) if r["clip_id"] == clip), None)
        if row is None or action not in {"use", "retake"} or not reason.strip():
            raise ValueError("เลือกเทกและระบุเหตุผล")
        if action == "use" and any(f["level"] == "retake" for f in row["findings"]):
            raise ValueError("เทกนี้ต้องอัดใหม่")
        path = packet / "workflow" / "decisions.json"
        path.parent.mkdir(exist_ok=True)
        decisions = read_optional(path, {})
        previous = decisions.get(clip, {})
        decisions[clip] = {"action": action, "reason": reason.strip(), "at": datetime.now(UTC).isoformat(),
                           "history": [*previous.get("history", []), {k: v for k, v in previous.items() if k != "history"}]
                           if previous else []}
        atomic_json(path, decisions)
        return refresh(packet, ffmpeg)


def manifest_rows(jobs, clips):
    rows = {}
    for job in jobs:
        clip = clips[job["source"]]
        rows[job["blind"]] = {
            "blind_id": job["blind"], "source_clip_id": job["source"], "participant_id": clip["speaker_id"],
            "is_team_member": str(clip["team_member"]).lower(), "source_offset_s": 0,
            "source_end_s": job["duration"], "masked_media_duration_s": job["duration"],
            "mp4_sha256": clip["mp4_sha256"], "webm_sha256": job["sha256"], "speech_mode": clip.get("speech_mode", ""),
        }
    return list(rows.values())


def package(packet, target, jobs, clips, ffmpeg):  # noqa: C901 (field tool frozen with the D-071 collection (closed 4 Dec 2026): kept as it ran)
    assigned = defaultdict(list)
    for job in jobs:
        assigned[(job["reviewer"], {"cue": "cue_review", "auto": "auto_review"}.get(job["kind"], "kits"))].append(job)
    for (reviewer, group), tasks in assigned.items():
        folder = target / group / reviewer
        cue = group != "kits"  # both draft reviews use the intake clip name and the labeller's draft dialog
        folder.mkdir(parents=True)
        task_rows, visual, audio = [], [], False
        for job in tasks:
            source, blind = job["source"], job["blind"]
            source_mp4 = packet / clips[source]["mp4_path"]
            task_rows.append({"งาน": job["role"], "คลิป": source if cue else blind})
            if job["kind"] == "auto":
                # Drafts from the frozen proposer (research.autolabel propose --into-packets); the kit pairs each
                # clip with its own rows, like the cue review. Before the proposer runs there is nothing to pair.
                shutil.copyfile(source_mp4, folder / f"{source}.mp4")
                drafts_path = packet / "drafts" / f"{clips[source]['speaker_id']}_auto_draft.jsonl"
                if drafts_path.exists():
                    drafts = [line for line in drafts_path.read_text(encoding="utf-8").splitlines()
                              if line.strip() and json.loads(line)["clip_id"] == source]
                    (folder / f"{source}.jsonl").write_text("\n".join(drafts) + "\n", encoding="utf-8")
            elif cue:
                shutil.copyfile(source_mp4, folder / f"{source}.mp4")
                drafts_path = packet / "drafts" / f"{clips[source]['speaker_id']}_cue_draft.jsonl"
                drafts = [line for line in drafts_path.read_text(encoding="utf-8").splitlines()
                          if json.loads(line)["clip_id"] == source]
                (folder / f"{source}.jsonl").write_text("\n".join(drafts) + "\n", encoding="utf-8")
            elif job["kind"] == "visual":
                dest = folder / "clips" / f"{blind}.mp4"
                dest.parent.mkdir(exist_ok=True)
                subprocess.run([ffmpeg, "-v", "error", "-i", str(source_mp4), "-map", "0:v:0", "-map", "0:a:0",
                                "-map_metadata", "-1", "-c", "copy", "-movflags", "+faststart", str(dest)],
                               check=True, capture_output=True)
                visual.append(blind)
            else:
                wav_dir = folder / "audio"
                wav_dir.mkdir(exist_ok=True)
                shutil.copyfile(packet / "audio" / f"{source}.wav", wav_dir / f"{blind}.wav")
                audio = True
        write_csv(folder / "tasks.csv", ["งาน", "คลิป"], task_rows)
        if cue or visual:
            html = "review_cues.html" if cue else "label_video.html"
            shutil.copyfile(REPO / "research" / "labeler" / "index.html", folder / html)
        if visual:
            write_csv(folder / f"{reviewer}_order_and_time.csv", ["ลำดับ", "คลิป"],
                      [{"ลำดับ": i, "คลิป": blind} for i, blind in enumerate(sorted(visual), 1)])
        if audio:
            shutil.copyfile(REPO / "research" / "listen" / "index.html", folder / "label_audio.html")


def current_packets(field_root: Path) -> dict[str, Path]:
    """Latest packet of every recorded speaker (current.json names it), demo packets left out."""
    packets = {}
    for pointer in sorted(field_root.glob("*/current.json")):
        packet = pointer.parent / read_json(pointer)["sha256"]
        if (packet / "status.json").is_file() and read_json(packet / "status.json").get("status") != "demo":
            packets[pointer.parent.name] = packet
    return packets


def eligible_jobs(packet: Path, *, accept_legacy=False) -> list[dict]:
    state = read_json(packet / "status.json")
    rows = clip_states(packet, state)
    ready = {r["clip_id"] for r in rows if r["qc_status"] == "ready"}
    under_review = {r["clip_id"] for r in rows if r["qc_status"] == "review"}
    return [job for job in load_jobs(packet)
            if (job["source"] in ready and not state["missing_slots"])
            or (accept_legacy and job["legacy"] and job["source"] in under_review)]


def refresh(packet: Path, ffmpeg: str) -> Path | None:
    """Call under the speaker lock. Publish the exact ready subset as an immutable kit."""
    state = read_json(packet / "status.json")
    jobs = eligible_jobs(packet)
    if not jobs:
        return None
    # The release names the jobs, the exact tool pages and the proposer drafts copied into it, so a fixed
    # labeller or newly written drafts give a new kit.
    tools = [hashlib.sha256((REPO / "research" / name / "index.html").read_bytes()).hexdigest() for name in ("labeler", "listen")]
    auto_drafts = packet / "drafts" / f"{state['speaker_id']}_auto_draft.jsonl"
    if auto_drafts.exists():
        tools.append(hashlib.sha256(auto_drafts.read_bytes()).hexdigest())
    fingerprint = hashlib.sha256(json.dumps([jobs, tools], sort_keys=True).encode()).hexdigest()
    root = packet / "workflow" / "releases"
    root.mkdir(parents=True, exist_ok=True)
    release = root / fingerprint[:16]
    if not release.exists():
        with TemporaryDirectory(dir=root) as temp:
            target = Path(temp) / "release"
            target.mkdir()
            clips = {row["clip_id"]: row for row in state["clips"]}
            package(packet, target, jobs, clips, ffmpeg)
            target.rename(release)
    return release
