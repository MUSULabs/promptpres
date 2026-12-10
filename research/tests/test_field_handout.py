"""D-082: one hand-out folder per rater and one receive for every speaker, on synthetic packets."""
import csv
import hashlib
import json
import shutil
from zipfile import ZipFile

import pytest

from research import field_handout, field_returns
from research import field_workflow as workflow


def fake_remux(args, **_):
    # The visual kit remuxes with ffmpeg; a byte copy is enough for the folder checks.
    shutil.copyfile(args[args.index("-i") + 1], args[-1])


def make_packet(field_root, speaker):
    sha = hashlib.sha256(speaker.encode()).hexdigest()
    packet = field_root / speaker / sha
    for folder in ("media", "audio", "drafts"):
        (packet / folder).mkdir(parents=True)
    (field_root / speaker / ".blind-key").write_text("secret", encoding="utf-8")
    (field_root / speaker / "current.json").write_text(json.dumps({"sha256": sha}), encoding="utf-8")
    clips, cue, auto = [], [], []
    for take, rep in workflow.SLOT_ORDER:
        clip = f"{speaker}_{take}_0{rep}"
        (packet / "media" / f"{clip}.mp4").write_bytes(clip.encode() * 10)
        (packet / "audio" / f"{clip}.wav").write_bytes(b"wav" + clip.encode())
        clips.append({"clip_id": clip, "take": take, "rep": str(rep), "duration_s": "8", "webm_sha256": clip,
                      "mp4_path": f"media/{clip}.mp4", "mp4_sha256": clip, "speaker_id": speaker, "team_member": False})
        rows = auto if take == "T0" else cue
        rows.append({"clip_id": clip, "annotation_id": f"{clip}-1"})
    for name, rows in (("cue", cue), ("auto", auto)):
        (packet / "drafts" / f"{speaker}_{name}_draft.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    status = {"speaker_id": speaker, "split": "main", "team_member": False, "previous_sha256": None,
              "missing_slots": [], "status": "ready", "sha256": sha, "clips": clips}
    (packet / "status.json").write_text(json.dumps(status), encoding="utf-8")
    (packet / "qc.json").write_text(json.dumps([{"clip_id": c["clip_id"], "findings": []} for c in clips]),
                                    encoding="utf-8")
    return packet


@pytest.fixture
def private_root(tmp_path, monkeypatch):
    monkeypatch.setattr(workflow.subprocess, "run", fake_remux)
    for speaker in ("N01", "N03"):
        make_packet(tmp_path / "field_reading", speaker)
    return tmp_path


def test_handout_gathers_every_job_per_rater_and_never_overwrites(private_root):
    result = field_handout.build(private_root, "ffmpeg", day="2026-12-05")
    folder = result["folder"]
    assert folder.name == "2026-12-05"
    packets = workflow.current_packets(private_root / "field_reading")
    expected = {}
    for packet in packets.values():
        for job in workflow.eligible_jobs(packet):
            expected[job["reviewer"]] = expected.get(job["reviewer"], 0) + 1
    assert result["jobs"] == expected and sum(expected.values()) == result["all_jobs"]
    # The owner reviews both speakers' T0 drafts; each clip comes with its own drafts only.
    review = folder / "A1" / "1_ตรวจป้ายร่าง_A1"
    for speaker in ("N01", "N03"):
        rows = (review / f"{speaker}_T0_01.jsonl").read_text(encoding="utf-8").splitlines()
        assert [json.loads(row)["clip_id"] for row in rows] == [f"{speaker}_T0_01"]
        assert (review / f"{speaker}_T0_01.mp4").read_bytes() == (packets[speaker] / "media" / f"{speaker}_T0_01.mp4").read_bytes()
    # One app per rater replaces the per-step pages.
    assert not list(folder.glob("*/*/*.html")) and not (folder / "A1" / "คู่มือภาพ").exists()
    app = (field_handout.APP).read_bytes()
    assert all((folder / rater / "เริ่มที่นี่.html").read_bytes() == app for rater in ("A1", "A2", "A3"))
    # N03 is an audit speaker: A2 and A3 get its T0 as a numbered blind visual set, no speaker code in the path.
    for rater in ("A2", "A3"):
        sets = sorted((folder / rater / f"3_ติดป้ายภาพ_{rater}").glob("ชุด*"))
        assert sets and all("N0" not in path.name for path in sets)
        assert [path.name for path in sets] == [f"ชุด{n:02d}" for n in range(1, len(sets) + 1)]
        assert (sets[0] / f"{rater}_order_and_time.csv").is_file()
        assert (folder / rater / "ส่งคืน").is_dir() and (folder / rater / "เริ่มที่นี่.html").is_file()
        assert any((folder / rater / f"2_ฟังเสียง_{rater}").glob("D071-*.wav"))
    # The set-to-speaker list stays beside the day folder, never inside what gets copied to a USB stick.
    assert not (folder / "ชุดงาน_PRIVATE.csv").exists() and result["private_list"].parent == folder.parent
    with result["private_list"].open(encoding="utf-8") as file:
        private = list(csv.DictReader(file))
    assert {row["speaker"] for row in private} >= {"N03"}
    for row in private:
        copied = folder / row["rater"] / f"3_ติดป้ายภาพ_{row['rater']}" / row["set"] / "clips" / f"{row['blind']}.mp4"
        assert hashlib.sha256(copied.read_bytes()).hexdigest() == row["sha256"]
    # ข้อมูลงาน.json lists every job of the rater, and every path in it is really in the folder.
    for rater in ("A1", "A2", "A3"):
        info = json.loads((folder / rater / "ข้อมูลงาน.json").read_text(encoding="utf-8"))
        assert info["format"] == "promptpres-handout-v1" and info["rater"] == rater
        assert info["manual_version"] == "ANNOTATION_MANUAL_N1_N2_V1.1"
        assert len(info["jobs"]) == result["jobs"][rater]
        assert len({job["result"] for job in info["jobs"]}) == len(info["jobs"])
        for job in info["jobs"]:
            assert (folder / rater / job["media"]).is_file() and job["duration"] > 0
            assert job["task"] != "review" or (folder / rater / job["drafts"]).is_file()
        # Working order: machine drafts, then drafts from the prompts, then visual labelling, then listening.
        steps = [(job["task"], job.get("draft")) for job in info["jobs"]]
        assert steps == sorted(steps, key=[("review", "auto"), ("review", "cue"), ("visual", None), ("listen", None)].index)
        visual = [job for job in info["jobs"] if job["task"] == "visual"]
        assert all(job["result"] == f"{rater}_{job['id']}.json" and job["position"] >= 1 for job in visual)
    a1 = json.loads((folder / "A1" / "ข้อมูลงาน.json").read_text(encoding="utf-8"))
    assert "N01_T0_01_A1_auto_reviewed.jsonl" in {job["result"] for job in a1["jobs"]} and result["held"] == []
    assert a1["jobs"][0]["draft"] == "auto" and {job["draft"] for job in a1["jobs"] if job["task"] == "review"} == {"auto", "cue"}
    # Blind jobs never say which take (audit) or speaker they come from.
    for rater in ("A2", "A3"):
        shown = (folder / rater / "ข้อมูลงาน.json").read_text(encoding="utf-8")
        assert "อิสระ" not in shown and "T3" not in shown and "T0" not in shown and "blind" not in shown
        listen = [job for job in json.loads(shown)["jobs"] if job["task"] != "review"]
        assert listen and all("N0" not in json.dumps(job, ensure_ascii=False) for job in listen)
    again = field_handout.build(private_root, "ffmpeg", day="2026-12-05")
    assert again["folder"].name == "2026-12-05_2" and (folder / "A1").is_dir()
    assert not any((private_root / "field_reading").glob("*/returns/*.receipt.json"))


def test_receive_all_routes_each_file_to_its_speaker(private_root):
    field_root = private_root / "field_reading"
    packets = workflow.current_packets(field_root)
    audio = {speaker: next(job for job in workflow.eligible_jobs(packet) if job["kind"] == "audio")
             for speaker, packet in packets.items()}

    def listened(job):
        return (f"clip_id,criterion,start_s,end_s,label\r\n{job['blind']},S3,,,{field_returns.NO_EVENTS}\r\n"
                .encode("utf-8-sig"))

    returned = private_root / "ส่งคืน"
    returned.mkdir()
    first = audio["N01"]["file"]
    (returned / first.replace(".csv", " (1).csv")).write_bytes(listened(audio["N01"]))
    with ZipFile(returned / "A2_ชุด.zip", "w") as bundle:
        bundle.writestr("งานของฉัน/" + audio["N03"]["file"], listened(audio["N03"]))
    (returned / "บันทึก.json").write_text("{}", encoding="utf-8")
    (returned / "อ่านก่อน.txt").write_text("ไม่ใช่ผล", encoding="utf-8")  # not a result type: skipped
    (returned / "1_ตรวจป้ายร่าง_A2").mkdir()  # a hand-out input folder: never read
    (returned / "1_ตรวจป้ายร่าง_A2" / "N01_T1_01.jsonl").write_text("{}", encoding="utf-8")
    entries = field_returns.receive_all(field_root, [returned])
    by_job = {entry.get("job_file"): entry for entry in entries}
    assert by_job[first]["status"] == "accepted" and by_job[first]["speaker"] == "N01"
    assert by_job[audio["N03"]["file"]]["status"] == "accepted" and by_job[audio["N03"]["file"]]["speaker"] == "N03"
    assert {entry["file"] for entry in entries} & {"อ่านก่อน.txt", "N01_T1_01.jsonl"} == set()
    junk = next(entry for entry in entries if entry["file"] == "บันทึก.json")
    assert junk["status"] == "rejected" and "ชื่อไฟล์ไม่ตรง" in junk["message"]
    assert (field_root / "N01" / "returns" / f"{first}.receipt.json").is_file()
    status = (private_root / "handout" / "สถานะงาน.html").read_text(encoding="utf-8")
    assert "รับแล้ว" in status and "บันทึก.json" in status
    # Opening the status page later keeps the last problems.
    assert "บันทึก.json" in field_returns.write_status(field_root).read_text(encoding="utf-8")
    again = field_returns.receive_all(field_root, [returned])
    assert {entry["status"] for entry in again if entry.get("job_file")} == {"duplicate"}


def listened(job):
    return (f"clip_id,criterion,start_s,end_s,label\r\n{job['blind']},S3,,,{field_returns.NO_EVENTS}\r\n"
            .encode("utf-8-sig"))


def test_receive_all_reports_a_bad_zip_without_stopping(private_root, tmp_path):
    field_root = private_root / "field_reading"
    job = next(job for job in workflow.eligible_jobs(workflow.current_packets(field_root)["N01"]) if job["kind"] == "audio")
    returned = tmp_path / "ส่งคืน"
    returned.mkdir()
    (returned / "A_broken.zip").write_bytes(b"not a zip")  # sorts before the good file
    (returned / job["file"]).write_bytes(listened(job))
    entries = field_returns.receive_all(field_root, [returned])
    assert {entry["file"]: entry["status"] for entry in entries} == {"A_broken.zip": "rejected", job["file"]: "accepted"}


def test_receive_all_never_guesses_between_differing_browser_copies(private_root, tmp_path):
    field_root = private_root / "field_reading"
    audio = [job for job in workflow.eligible_jobs(workflow.current_packets(field_root)["N01"]) if job["kind"] == "audio"]
    same, differ = audio[0], audio[1]
    returned = tmp_path / "ส่งคืน"
    returned.mkdir()
    for name in (same["file"], same["file"].replace(".csv", " (1).csv")):
        (returned / name).write_bytes(listened(same))
    (returned / differ["file"]).write_bytes(listened(differ))
    (returned / differ["file"].replace(".csv", " (1).csv")).write_bytes(
        f"clip_id,criterion,start_s,end_s,label\r\n{differ['blind']},S3,1.0,1.4,เอ่อ\r\n".encode("utf-8-sig"))
    entries = {entry["job_file"]: entry for entry in field_returns.receive_all(field_root, [returned])}
    assert entries[same["file"]]["status"] == "accepted"
    assert entries[differ["file"]]["status"] == "rejected" and "เนื้อหาต่างกัน" in entries[differ["file"]]["message"]
    assert not (field_root / "N01" / "returns" / f"{differ['file']}.receipt.json").exists()


def test_handout_holds_back_a_draft_review_without_drafts(private_root):
    packet = workflow.current_packets(private_root / "field_reading")["N03"]
    (packet / "drafts" / "N03_auto_draft.jsonl").write_text("", encoding="utf-8")
    result = field_handout.build(private_root, "ffmpeg", day="2026-12-06")
    review = result["folder"] / "A1" / "1_ตรวจป้ายร่าง_A1"
    assert [item["file"] for item in result["held"]] == ["N03_T0_01_A1_auto_reviewed.jsonl"]
    assert not (review / "N03_T0_01.mp4").exists() and (review / "N01_T0_01.mp4").is_file()
    assert "N03_T0_01" not in (result["folder"] / "A1" / "ข้อมูลงาน.json").read_text(encoding="utf-8")
    assert result["jobs"]["A2"] > 0 and result["jobs"]["A3"] > 0


def test_receive_takes_the_app_csv_with_an_unsure_column(private_root, tmp_path):
    field_root = private_root / "field_reading"
    audio = [job for job in workflow.eligible_jobs(workflow.current_packets(field_root)["N01"]) if job["kind"] == "audio"]
    returned = tmp_path / "ส่งคืน"
    returned.mkdir()
    header = "clip_id,criterion,start_s,end_s,label,unsure\r\n"
    (returned / audio[0]["file"]).write_bytes(
        (header + f"{audio[0]['blind']},S3,1.0,1.4,เอ่อ,true\r\n{audio[0]['blind']},S3,2.0,2.4,อืม,false\r\n").encode("utf-8-sig"))
    (returned / audio[1]["file"]).write_bytes((header + f"{audio[1]['blind']},S3,1.0,1.4,เอ่อ,maybe\r\n").encode("utf-8-sig"))
    entries = {entry["job_file"]: entry for entry in field_returns.receive_all(field_root, [returned])}
    assert entries[audio[0]["file"]]["status"] == "accepted"
    assert entries[audio[1]["file"]]["status"] == "rejected"
    rows = field_returns.audio_records(audio[0], (returned / audio[0]["file"]).read_text(encoding="utf-8-sig"))
    assert [row["unsure"] for row in rows] == ["true", "false"]
    old = field_returns.audio_records(audio[0], listened(audio[0]).decode("utf-8-sig"))
    assert old[0]["unsure"] == "false"
