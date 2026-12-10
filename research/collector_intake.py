"""D-071 recorder ZIP -> constant-frame-rate mp4, private register and DRAFT cue labels.

The offline recorder research/collector/index.html exports one ZIP per speaker:

    video/<speaker>_<take>_<nn>.webm   accepted takes only (T0 natural, T1 hands, T2 gaze, T3 voice)
    steps.csv                          one row per step: cue rows and TRANSITION rows, times in video seconds
    markers.csv                        operator marks (search aids only, never labels)
    session.json                       speaker ID, team flag, paper-consent tick, split, plan, actual camera/mic

This script, run by the data custodian:

1. validates the ZIP (file names, consent tick, speaker ID, sha256 of every video against session.json, step
   times in order and inside the video);
2. converts each WebM with ffmpeg to H.264/AAC mp4 at a constant 30 fps (MediaRecorder WebM has a variable
   frame rate and no duration in its header; the conversion keeps time 0, so step times stay valid);
3. appends one row per clip to the PRIVATE register (default vault Data/Research_Private/D071/register.csv,
   outside git) with both sha256 values;
4. turns steps.csv into DRAFT label records (JSONL): one record per cue step of T1-T3, starting
   `--drop-s` (0.5 s) after the cue and ending at the cue offset; TRANSITION rows and T0 give no record.
   Every record says `label_source: cue_derived`, `verified: false`, `tier: DRAFT_CUE`: it is what the speaker
   was asked to do, not what a person saw. A person checks and corrects it before it becomes a label.

Usage (repository root):
    python -m research.collector_intake N01_D071.zip [...] [--private-root DIR] [--register CSV]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

REPO = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = REPO.parents[1] / "Data" / "Research_Private" / "D071"
SESSION_FORMAT = "promptpres-collector-session-v1"
READING_SCENARIO = "D071-scenario-v2"
DRAFT_FORMAT = "promptpres-cue-draft-v1"
SPEAKER = re.compile(r"^N[0-9]{2}$")
SPLITS = {"main", "pilot", "practice"}
LAYERS = {
    "N1_function": ("n1", {"GESTURE", "REST_OR_HOLD", "ADAPTOR_MANIPULATION"}),
    "N2_direction": ("n2", {"CAMERA_REGION", "NOTES", "OTHER"}),
    "S3_voice": ("s3", {"SPEECH", "PAUSE", "FILLER", "CONFUSER"}),
}
DROP_S = 0.5
FPS = 30
TIME_TOL_S = 0.5
REGISTER_COLUMNS = [
    "intake_at", "speaker_id", "clip_id", "take", "rep", "nn", "split", "team_member", "consent_paper_signed",
    "scenario_version", "tool_version", "time_scale", "recorded_at", "duration_s", "width", "height", "fps",
    "audio_hz", "webm_sha256", "mp4_sha256", "mp4_path", "zip_name", "draft_records",
    "speech_mode", "topic_id", "reading_version",
]

def speech_mode(scenario: str, take: str) -> str:
    if scenario == READING_SCENARIO:
        return "read_baseline" if take == "T0" else "read_cued"
    return "natural" if take == "T0" else "scripted"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(text: str) -> list[dict]:
    """Recorder CSV: optional BOM, `#` comment lines, then a header row."""
    lines = [line for line in text.lstrip("﻿").splitlines() if not line.startswith("#")]
    return list(csv.DictReader(io.StringIO("\n".join(lines))))


# ---------------------------------------------------------------- validation
def check_session(session: dict, allow_test: bool) -> None:
    if session.get("format") != SESSION_FORMAT:
        raise ValueError(f"session.json format must be {SESSION_FORMAT}")
    if not SPEAKER.match(str(session.get("speaker_id", ""))):
        raise ValueError("speaker_id must look like N01")
    if session.get("consent_paper_signed") is not True:
        raise ValueError("the paper consent tick is missing; do not take in this ZIP")
    if not isinstance(session.get("team_member"), bool) or session.get("split") not in SPLITS:
        raise ValueError("team_member must be true/false and split one of " + ", ".join(sorted(SPLITS)))
    if float(session.get("time_scale", 1)) != 1 and not allow_test:
        raise ValueError("this ZIP comes from the shortened test mode (time_scale < 1); use --allow-test for tests only")


def check_names(names: list[str], session: dict) -> dict[str, dict]:
    speaker = session["speaker_id"]
    clip_re = re.compile(rf"^{speaker}_T[0-3]_[0-9]{{2}}$")
    clips = session.get("clips", [])
    if len(set(clips)) != len(clips) or not clips or not all(clip_re.match(c) for c in clips):
        raise ValueError(f"session.json clips must be distinct names like {speaker}_T1_01")
    expected = {"session.json", "steps.csv", "markers.csv", *(f"video/{c}.webm" for c in clips)}
    if set(names) != expected or len(names) != len(expected):
        extra, missing = sorted(set(names) - expected), sorted(expected - set(names))
        raise ValueError(f"ZIP contents do not match session.json (extra {extra}, missing {missing})")
    takes = {t["clip_id"]: t for t in session.get("takes", []) if t.get("status") == "accepted"}
    if set(takes) != set(clips):
        raise ValueError("session.json clips and accepted takes differ")
    return takes


def check_steps(steps: list[dict], clips: list[str]) -> dict[str, list[dict]]:
    by_clip: dict[str, list[dict]] = {c: [] for c in clips}
    for row in steps:
        if row["clip_id"] not in by_clip:
            raise ValueError(f"steps.csv names an unknown clip {row['clip_id']}")
        if row["kind"] not in {"cue", "transition"}:
            raise ValueError(f"steps.csv kind must be cue or transition, not {row['kind']}")
        if row["kind"] == "cue" and row["layer"] and row["code"] not in LAYERS.get(row["layer"], ("", set()))[1]:
            raise ValueError(f"{row['clip_id']} step {row['step_index']}: code {row['code']} is not in layer {row['layer']}")
        row["onset_s"], row["offset_s"] = float(row["onset_s"]), float(row["offset_s"])
        by_clip[row["clip_id"]].append(row)
    for clip, rows in by_clip.items():
        if not any(r["kind"] == "cue" for r in rows):
            raise ValueError(f"steps.csv has no cue for {clip}")
        previous = 0.0
        for r in rows:
            if not previous - 1e-3 <= r["onset_s"] <= r["offset_s"]:
                raise ValueError(f"{clip} step {r['step_index']}: times out of order")
            previous = r["offset_s"]
    return by_clip


def read_archive(path: Path, allow_test: bool) -> dict:
    with ZipFile(path) as archive:
        names = archive.namelist()
        if "session.json" not in names:
            raise ValueError(f"{path.name}: session.json is missing")
        session = json.loads(archive.read("session.json").decode("utf-8"))
        check_session(session, allow_test)
        takes = check_names(names, session)
        steps = check_steps(read_csv(archive.read("steps.csv").decode("utf-8")), session["clips"])
        markers = read_csv(archive.read("markers.csv").decode("utf-8"))
        if any(m["clip_id"] not in takes for m in markers):
            raise ValueError(f"{path.name}: markers.csv names an unknown clip")
        for clip, take in takes.items():
            if sha256(archive.read(f"video/{clip}.webm")) != take.get("sha256"):
                raise ValueError(f"{path.name}: video/{clip}.webm does not match its sha256 in session.json")
    return {"path": path, "session": session, "takes": takes, "steps": steps, "markers": markers}


# ---------------------------------------------------------------- conversion
def probe(path: Path, ffprobe: str) -> dict:
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                          "stream=codec_type,width,height,avg_frame_rate,sample_rate:format=duration,start_time",
                          "-of", "json", str(path)], check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    if video is None or audio is None:
        raise ValueError(f"{path.name}: needs one video and one audio stream")
    num, _, den = video["avg_frame_rate"].partition("/")
    return {"duration_s": round(float(data["format"]["duration"]), 3), "width": video["width"],
            "height": video["height"], "fps": round(float(num) / float(den or 1), 3),
            "audio_hz": int(audio["sample_rate"]), "start_s": float(data["format"].get("start_time") or 0)}


def to_mp4(webm: Path, mp4: Path, ffmpeg: str) -> None:
    mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(webm), "-map", "0:v:0", "-map", "0:a:0",
                    "-fps_mode", "cfr", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(mp4)],
                   check=True)


# ---------------------------------------------------------------- draft labels
def steps_to_drafts(rows: list[dict], session: dict, drop_s: float = DROP_S, created_at: str = "") -> list[dict]:
    """Cue rows of one clip -> DRAFT records [onset + drop, offset); transitions and unlabelled steps skipped."""
    drop = drop_s * float(session.get("time_scale", 1))
    counters: dict[str, int] = {}
    out = []
    for row in rows:
        if row["kind"] != "cue" or row["layer"] not in LAYERS:
            continue
        start, end = row["onset_s"] + drop, row["offset_s"]
        if end - start <= 0:
            continue
        short = LAYERS[row["layer"]][0]
        counters[short] = counters.get(short, 0) + 1
        out.append({
            "format": DRAFT_FORMAT, "annotation_id": f"{row['clip_id']}-{short}{counters[short]:03d}",
            "clip_id": row["clip_id"], "speaker_id": session["speaker_id"], "take": row["take"], "rep": int(row["rep"]),
            "step_index": int(row["step_index"]), "block": row["block"], "layer": row["layer"],
            "start_s": round(start, 3), "end_s": round(end, 3), "draft_label": row["code"], "variant": row["variant"],
            "flags": [f for f in row["flags"].split(";") if f], "scope": row["scope"],
            "cue_onset_s": row["onset_s"], "cue_offset_s": row["offset_s"], "drop_after_cue_s": round(drop, 3),
            "tier": "DRAFT_CUE", "label_source": "cue_derived", "verified": False,
            "scenario_version": session.get("scenario_version"), "created_at": created_at,
        })
    return out


# ---------------------------------------------------------------- register
def read_register(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {row["clip_id"]: row for row in csv.DictReader(f)}


def append_register(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    if not new:
        with path.open(encoding="utf-8", newline="") as source:
            reader = csv.DictReader(source)
            if reader.fieldnames == REGISTER_COLUMNS[:-3]:
                rows = [
                    row | {"speech_mode": speech_mode(row["scenario_version"], row["take"])} for row in reader
                ] + rows
                new = True
        if new:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                                             delete=False) as upgraded:
                writer = csv.DictWriter(upgraded, fieldnames=REGISTER_COLUMNS)
                writer.writeheader()
                writer.writerows(rows)
            Path(upgraded.name).replace(path)
            return
    with open(path, "a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=REGISTER_COLUMNS)
        if new:
            writer.writeheader()
        writer.writerows(rows)


def inside_repo(path: Path) -> bool:
    return path.resolve().is_relative_to(REPO)


# ---------------------------------------------------------------- one ZIP
def intake(data: dict, root: Path, registered: dict, args) -> list[dict]:
    session, now = data["session"], datetime.now(UTC).isoformat(timespec="seconds")
    speaker = session["speaker_id"]
    rows, drafts = [], []
    with ZipFile(data["path"]) as archive, tempfile.TemporaryDirectory(dir=root, prefix=".intake-") as tmp:
        for clip, take in sorted(data["takes"].items()):
            if clip in registered:
                if registered[clip]["webm_sha256"] != take["sha256"]:
                    raise ValueError(f"{clip} is already in the register with a different file")
                print(f"{clip}: already registered, skipped")
                continue
            webm = Path(tmp) / f"{clip}.webm"
            webm.write_bytes(archive.read(f"video/{clip}.webm"))
            mp4 = root / "media" / speaker / f"{clip}.mp4"
            to_mp4(webm, mp4, args.ffmpeg)
            info = probe(mp4, args.ffprobe)
            steps = data["steps"][clip]
            if steps[-1]["offset_s"] > info["duration_s"] + TIME_TOL_S:
                raise ValueError(f"{clip}: steps end at {steps[-1]['offset_s']} s but the video is {info['duration_s']} s")
            clip_drafts = steps_to_drafts(steps, session, args.drop_s, now)
            drafts += clip_drafts
            rows.append(register_row(session, take, info, mp4, root, data["path"].name, len(clip_drafts), now)
                        | {"webm_sha256": take["sha256"], "mp4_sha256": file_sha256(mp4)})
        keep = root / "sessions" / speaker
        keep.mkdir(parents=True, exist_ok=True)
        for name in ("session.json", "steps.csv", "markers.csv"):
            (keep / name).write_bytes(archive.read(name))
    if drafts:
        out = root / "drafts" / f"{speaker}_cue_draft.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in drafts)
    return rows


def register_row(session: dict, take: dict, info: dict, mp4: Path, root: Path, zip_name: str, n: int, now: str) -> dict:
    return {
        "intake_at": now, "speaker_id": session["speaker_id"], "clip_id": take["clip_id"], "take": take["take"],
        "rep": take["rep"], "nn": take["nn"], "split": session["split"], "team_member": session["team_member"],
        "consent_paper_signed": session["consent_paper_signed"], "scenario_version": session.get("scenario_version"),
        "tool_version": session.get("tool_version"), "time_scale": session.get("time_scale", 1),
        "recorded_at": take.get("started_at"), "duration_s": info["duration_s"], "width": info["width"],
        "height": info["height"], "fps": info["fps"], "audio_hz": info["audio_hz"],
        "mp4_path": mp4.relative_to(root).as_posix(), "zip_name": zip_name, "draft_records": n,
        "speech_mode": speech_mode(session.get("scenario_version"), take["take"]),
        "topic_id": session.get("topic_id"), "reading_version": session.get("reading_version"),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validate D-071 recorder ZIPs, convert clips and write the private register.")
    ap.add_argument("zips", nargs="+", help="<speaker>_D071.zip files from research/collector/index.html")
    ap.add_argument("--private-root", default=str(DEFAULT_ROOT), help="private output folder (outside git)")
    ap.add_argument("--register", help="register CSV (default <private-root>/register.csv)")
    ap.add_argument("--drop-s", type=float, default=DROP_S, help="seconds dropped after each cue (default 0.5)")
    ap.add_argument("--allow-test", action="store_true", help="accept ZIPs from the shortened test mode (tests only)")
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--ffprobe", default="ffprobe")
    args = ap.parse_args(argv)

    root = Path(args.private_root)
    register = Path(args.register) if args.register else root / "register.csv"
    if inside_repo(root) or inside_repo(register):
        raise SystemExit("the private root and register must be outside the git repository")
    if not shutil.which(args.ffmpeg) or not shutil.which(args.ffprobe):
        raise SystemExit("ffmpeg and ffprobe are needed")
    archives = [read_archive(Path(p), args.allow_test) for p in args.zips]
    root.mkdir(parents=True, exist_ok=True)
    registered = read_register(register)
    for data in archives:
        rows = intake(data, root, registered, args)
        append_register(register, rows)
        registered.update({r["clip_id"]: r for r in rows})
        print(f"{data['path'].name}: {len(rows)} clip(s) converted and registered")
    print(f"register: {register}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
