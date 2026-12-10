import csv
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

from research import collector_intake as ci
from research import practice_check as practice

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg not installed")
STEP_COLUMNS = ["clip_id", "speaker_id", "take", "rep", "step_index", "kind", "block", "code", "layer", "variant",
                "flags", "scope", "planned_s", "onset_s", "offset_s", "instruction_th"]


def step(clip, take, i, kind, code, layer, onset, offset, flags=""):
    return {"clip_id": clip, "speaker_id": "N01", "take": take, "rep": 1, "step_index": i, "kind": kind,
            "block": "main", "code": code, "layer": layer, "variant": "v", "flags": flags,
            "scope": "span" if layer else "none", "planned_s": offset - onset, "onset_s": onset, "offset_s": offset,
            "instruction_th": "พูด, ต่อ"}


def steps_csv(rows):
    lines = ["# PromptPre's D-071 test", "# times in video seconds", ",".join(STEP_COLUMNS)]
    for r in rows:
        lines.append(",".join(json.dumps(r[c], ensure_ascii=False) if isinstance(r[c], str) else str(r[c])
                              for c in STEP_COLUMNS))
    return "﻿" + "\r\n".join(lines) + "\r\n"


@pytest.fixture(scope="module")
def webm(tmp_path_factory):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    path = tmp_path_factory.mktemp("media") / "clip.webm"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=4", "-f", "lavfi",
                    "-i", "sine=f=440:d=4", "-c:v", "libvpx", "-b:v", "300k", "-c:a", "libopus", str(path)], check=True)
    return path.read_bytes()


def make_zip(tmp_path, webm, *, consent=True, time_scale=1, tamper=False, extra=None, split="pilot", camera_history=None):
    clips = ["N01_T0_01", "N01_T1_01"]
    digest = hashlib.sha256(webm).hexdigest()
    session = {
        "format": ci.SESSION_FORMAT, "speaker_id": "N01", "team_member": False, "consent_paper_signed": consent,
        "split": split, "scenario_version": "D071-scenario-v1", "tool_version": "test", "time_scale": time_scale,
        "clips": clips,
        "takes": [{"clip_id": c, "take": c.split("_")[1], "rep": 1, "nn": 1, "status": "accepted",
                   "sha256": "0" * 64 if tamper else digest, "started_at": "2026-11-30T09:00:00Z"} for c in clips]
                 + [{"clip_id": "N01_T1_02", "status": "rejected", "reason": "audio"}],
    }
    if camera_history:
        session.update(camera=camera_history[-1], camera_history=camera_history)
    rows = [step("N01_T0_01", "T0", 1, "transition", "TRANSITION", "", 0.0, 0.3),
            step("N01_T0_01", "T0", 1, "cue", "NATURAL", "", 0.3, 3.5),
            step("N01_T1_01", "T1", 1, "transition", "TRANSITION", "", 0.0, 1.0),
            step("N01_T1_01", "T1", 1, "cue", "REST_OR_HOLD", "N1_function", 1.0, 2.0, "holding_notes"),
            step("N01_T1_01", "T1", 2, "cue", "GESTURE", "N1_function", 2.0, 2.4),
            step("N01_T1_01", "T1", 3, "cue", "GESTURE", "N1_function", 2.4, 3.6)]
    path = tmp_path / "N01_D071.zip"
    with ZipFile(path, "w") as z:
        for c in clips:
            z.writestr(f"video/{c}.webm", webm)
        z.writestr("steps.csv", steps_csv(rows))
        z.writestr("markers.csv", "﻿# marks\r\nclip_id,t_s,note\r\nN01_T1_01,2.2,\"มือหลุด\"\r\n")
        z.writestr("session.json", json.dumps(session, ensure_ascii=False))
        if extra:
            z.writestr(extra, "x")
    return path


def run(tmp_path, zip_path, *more):
    root = tmp_path / "private"
    return ci.main([str(zip_path), "--private-root", str(root), *more]), root


def test_steps_to_drafts_drops_reaction_time_and_skips_transitions():
    rows = ci.check_steps(ci.read_csv(steps_csv([
        step("N01_T2_01", "T2", 1, "transition", "TRANSITION", "", 0.0, 3.0),
        step("N01_T2_01", "T2", 1, "cue", "NOTES", "N2_direction", 3.0, 11.0),
        step("N01_T2_01", "T2", 2, "cue", "OTHER", "N2_direction", 11.0, 11.4),
        step("N01_T2_01", "T2", 3, "cue", "FILLER", "S3_voice", 11.4, 21.4),
    ])), ["N01_T2_01"])["N01_T2_01"]
    drafts = ci.steps_to_drafts(rows, {"speaker_id": "N01", "time_scale": 1})
    assert [(d["draft_label"], d["start_s"], d["end_s"]) for d in drafts] == [("NOTES", 3.5, 11.0), ("FILLER", 11.9, 21.4)]
    assert all(d["label_source"] == "cue_derived" and d["verified"] is False and d["tier"] == "DRAFT_CUE" for d in drafts)
    assert [d["annotation_id"] for d in drafts] == ["N01_T2_01-n2001", "N01_T2_01-s3001"]
    scaled = ci.steps_to_drafts(rows, {"speaker_id": "N01", "time_scale": 0.1})
    assert scaled[1]["start_s"] == 11.05 and scaled[1]["drop_after_cue_s"] == 0.05


@needs_ffmpeg
def test_zip_becomes_cfr_mp4_register_and_drafts(tmp_path, webm):
    code, root = run(tmp_path, make_zip(tmp_path, webm))
    assert code == 0
    for clip in ("N01_T0_01", "N01_T1_01"):
        info = ci.probe(root / "media" / "N01" / f"{clip}.mp4", "ffprobe")
        assert info["fps"] == ci.FPS and abs(info["duration_s"] - 4) < 0.2
    with open(root / "register.csv", encoding="utf-8") as f:
        register = list(csv.DictReader(f))
    assert [r["clip_id"] for r in register] == ["N01_T0_01", "N01_T1_01"]
    assert register[1]["mp4_sha256"] == ci.file_sha256(root / "media" / "N01" / "N01_T1_01.mp4")
    assert register[1]["webm_sha256"] == hashlib.sha256(webm).hexdigest() and register[1]["consent_paper_signed"] == "True"
    assert register[0]["draft_records"] == "0" and register[1]["draft_records"] == "2"
    drafts = [json.loads(line) for line in (root / "drafts" / "N01_cue_draft.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(d["draft_label"], d["start_s"], d["end_s"], d["flags"]) for d in drafts] == [
        ("REST_OR_HOLD", 1.5, 2.0, ["holding_notes"]), ("GESTURE", 2.9, 3.6, [])]
    assert (root / "sessions" / "N01" / "markers.csv").exists()
    assert not list(root.glob(".intake-*"))

    code, _ = run(tmp_path, make_zip(tmp_path, webm))
    assert code == 0
    with open(root / "register.csv", encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 2


@needs_ffmpeg
@pytest.mark.parametrize(("kwargs", "message"), [
    ({"consent": False}, "consent"),
    ({"tamper": True}, "sha256"),
    ({"extra": "notes/name.txt"}, "do not match"),
    ({"time_scale": 0.05}, "test mode"),
])
def test_bad_zips_are_refused(tmp_path, webm, kwargs, message):
    with pytest.raises(ValueError, match=message):
        run(tmp_path, make_zip(tmp_path, webm, **kwargs))
    assert not (tmp_path / "private" / "register.csv").exists()


@needs_ffmpeg
def test_test_mode_needs_flag_and_register_must_stay_outside_git(tmp_path, webm):
    code, _ = run(tmp_path, make_zip(tmp_path, webm, time_scale=0.05), "--allow-test")
    assert code == 0
    with pytest.raises(SystemExit, match="outside the git"):
        ci.main([str(make_zip(tmp_path, webm)), "--private-root", str(ci.REPO / "data" / "never")])


def test_steps_out_of_order_are_refused():
    rows = ci.read_csv(steps_csv([step("N01_T1_01", "T1", 1, "cue", "GESTURE", "N1_function", 2.0, 1.0)]))
    with pytest.raises(ValueError, match="out of order"):
        ci.check_steps(rows, ["N01_T1_01"])
    rows = ci.read_csv(steps_csv([step("N01_T1_01", "T1", 1, "cue", "NOTES", "N1_function", 0.0, 1.0)]))
    with pytest.raises(ValueError, match="not in layer"):
        ci.check_steps(rows, ["N01_T1_01"])


def test_practice_reference_includes_missing_and_boundary_values():
    rows = {row[0]: row[-1] for row in practice.quality_rows({
        "face_pct": 90, "eyes_pct": 69.9, "wrists_pct": 80,
        "loudness_lufs": float("nan"), "clipped_pct": 0.1, "snr_db": 19.9,
    })}
    assert [rows[name] for name, *_ in practice.CHECKS] == [
        practice.PASS, practice.LOW, practice.PASS, practice.UNKNOWN, practice.PASS, practice.LOW,
    ]


def test_practice_requires_its_own_split_and_an_unused_private_output(tmp_path):
    archive = make_zip(tmp_path, b"test")
    output = tmp_path / "unused"
    with pytest.raises(ValueError, match="split=practice"):
        practice.check_practice(archive, output)
    assert not output.exists()
    with pytest.raises(ValueError, match="already exists"):
        practice.check_practice(archive, tmp_path)
    with pytest.raises(ValueError, match="hardware-test"):
        practice.check_practice(archive, ci.REPO / "not-a-private-output")


def test_practice_requires_camera_timestamp_evidence():
    snapshot = {"opened_at": "2026-11-30T09:05:00Z", "video": {"width": 640, "height": 360, "frameRate": 24}}
    session = {"camera": snapshot, "camera_history": []}
    assert "ไม่ระบุ" in practice.camera_lines(session, "invalid")[0]
    assert "ไม่ระบุ" in practice.camera_lines(session, "2026-11-30T09:00:00Z")[0]
    assert "640×360 · 24 fps" in practice.camera_lines(session, "2026-11-30T16:10:00+07:00")[0]


def test_practice_keeps_audio_results_when_extractor_fails(tmp_path, monkeypatch):
    def failed_extractor(args, **options):
        assert args[1:3] == ["-m", "research.features.video"] and options["check"]
        partial = tmp_path / "features" / "N99_T1_01.parquet"
        partial.touch()
        partial.with_suffix(".meta.json").touch()
        raise subprocess.CalledProcessError(12, args, stderr="native error")

    monkeypatch.setattr(practice.subprocess, "run", failed_extractor)
    monkeypatch.setattr(practice, "measure_audio", lambda *_: {"loudness_lufs": -20.0})
    row = {"mp4_path": "synthetic.mp4", "clip_id": "N99_T1_01", "duration_s": 4}
    metrics, notes = practice.inspect_clip(tmp_path, row)
    assert metrics == {"loudness_lufs": -20.0}
    assert any("12: native error" in note for note in notes)
    assert practice.quality_rows(metrics)[0][-1] == practice.UNKNOWN
    assert not list((tmp_path / "features").iterdir())


@needs_ffmpeg
def test_practice_can_retry_at_same_output_after_failed_intake(tmp_path, webm, monkeypatch):
    video_only = tmp_path / "silent.webm"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:d=1",
                    "-c:v", "libvpx", str(video_only)], check=True)
    archive = make_zip(tmp_path, video_only.read_bytes(), split="practice")
    output = tmp_path / "practice"
    with pytest.raises(SystemExit) as exc:
        practice.main([str(archive), "--out", str(output)])
    assert exc.value.code == 2
    assert not output.exists() and not list(tmp_path.glob(".practice-*"))

    archive = make_zip(tmp_path, webm, time_scale=0.5, split="practice")
    monkeypatch.setattr(practice, "inspect_clip", lambda *_: ({}, []))
    assert practice.check_practice(archive, output) == 1
    assert (output / "practice_report.md").is_file()
    assert not list(tmp_path.glob(".practice-*"))


@needs_ffmpeg
def test_practice_import_reports_real_extraction_on_synthetic_media(tmp_path, webm):
    from research.features.provenance import missing_models
    from research.features.video import MODELS_DIR

    if missing_models(MODELS_DIR):
        pytest.skip("extractor models are not installed")
    history = [
        {"opened_at": "2026-11-30T08:50:00Z", "video": {"width": 320, "height": 180, "frameRate": 24},
         "audio": {"channelCount": 1}},
        {"opened_at": "2026-11-30T09:10:00Z", "video": {"width": 1280, "height": 720, "frameRate": 60},
         "audio": {"channelCount": 2}},
    ]
    archive = make_zip(tmp_path, webm, time_scale=0.5, split="practice", camera_history=history)
    output = tmp_path / "practice"
    assert practice.check_practice(archive, output, expected_version="practice-locked") == 1
    report = (output / "practice_report.md").read_text(encoding="utf-8")
    assert len(list((output / "features").glob("*.parquet"))) == 2
    assert "DRAFT_CUE รวม: 3" in report
    assert report.count("320×180 · 24 fps") == 2 and "60 fps" not in report
    assert report.count("ค่าตั้งไมค์ตอนเริ่มเทก: 1 ช่อง") == 2
    assert "30.0 fps หลังแปลง" in report and "แทร็กเสียง" in report
    assert "ไม่ตรง (practice-locked)" in report
    assert "| ข้อมือซ้าย |" in report and "| ข้อมือขวา |" in report
    meta = json.loads((output / "features" / "N01_T1_01.meta.json").read_text(encoding="utf-8"))
    assert Path(meta["source"]["path"]) == output / "media" / "N01" / "N01_T1_01.mp4"
