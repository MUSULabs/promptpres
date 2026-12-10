"""Screen the old SC02 clips and build a masked labelling set (D-071, custodian tool).

D-071 (27 Nov 2026): new recordings become the main dataset; the usable part of the old SC02 set
(216 clips) is reused. This tool measures recording quality per clip, ranks the clips separately
for N1 (hands), N2 (face and eyes) and audio, picks a set of about 40-60 minutes of video spread
over the 15 primary (non-team) speakers and over scenario groups, and cuts masked copies for
annotators A1-A3 with research/make_masked_media.py. The 15 pilot items are never picked again.

Stages (from the repository root; everything is local and written outside git):

    python -m research.screen_sc02 measure   # quality numbers per clip       -> screen_metrics.csv
    python -m research.screen_sc02 select    # rank, pick, write the report   -> selection.csv, screen_report.md
    python -m research.screen_sc02 qc        # sample frames of the picked clips (quality check only)
    python -m research.screen_sc02 cut       # masked/<blind_id>.mp4, manifest, annotator order, kits

Quality is measured on the window that would be labelled (S01: speech onset + 30 s for 60 s, as in
the pilot; other clips: the full clip):
  N1     both_hands_pct  % of 10 fps feature-table rows with both hand models found
         wrists_pct      % of rows with both wrists seen (n1_obs = 2)
  N2     face_pct        % of rows with a face found
         eyes_pct        % of rows with head + eye features (n2_obs = 2)
         face_grey       median face-region grey level (dark face < 60, audit definition)
         eye_px          median width in pixels of the wider eye
  Camera camera_shift    median over 0.5 s steps of the SMALLER of the two top-corner changes
                         (mean |grey change| on a 160x90 thumbnail, each corner minus its own mean
                         so a light change is not counted). A person can move into one corner but
                         only a moving camera changes both; a still camera gives about 0-1
         camera_jumps_pct  % of steps where that value is above CAMERA_JUMP_GREY
  Audio  loudness_lufs   EBU R128 integrated loudness (ffmpeg ebur128)
         clipped_pct     % of sample frames at digital full scale (|x| >= 32767) in any channel
         noise_db        10th percentile of 50 ms RMS levels (dBFS) = background between words
         snr_db          95th minus 10th percentile of the 50 ms RMS levels (speech over noise)

LIMITS are screening design values for this set, not rubric thresholds; they and every rejection
reason are written to the report. Scenario ids are used only to spread the sampling
(EXPERIMENT_PROTOCOL_V1 §5.2), never as labels. Sample frames are looked at only to check
recording quality (D-069 item 8), never to make labels. Nothing is sent to a cloud service.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import random
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from research import make_masked_media as mm

REPO = mm.REPO
VAULT = mm.VAULT
DEFAULT_FEATURES = REPO / "data" / "research_features" / "v2.0.0"
DEFAULT_OUT = VAULT / "Data" / "Research_Private" / "D071" / "sc02_set"
DEFAULT_PILOT = mm.DEFAULT_PRIVATE / "pilot_v2.csv"
DEFAULT_PRACTICE = mm.DEFAULT_PRIVATE / "kits" / "_practice" / "PRACTICE-01.mp4"

PRIMARY_POOL = ("P02", "P03", "P04", "P05", "P06", "P07", "P08", "P10", "P11", "P12", "P13", "P14",
                "P15", "P16", "P17")               # EXPERIMENT_PROTOCOL_V1 §2, 15 non-team speakers
NATURAL = "S01"
VARIETY = ("S06", "S07", "S08", "S09", "S12")      # hand and head variety (D-069 GOLD scenarios)
FALLBACK = ("S02", "S03", "S04", "S05", "S10", "S11")

# Why these values (first run on all 216 clips, 27-28 Nov 2026):
# - the hand model often loses a hand that holds paper or is clasped while both wrists stay in frame,
#   so N1 is gated on wrists in frame; hand-model coverage only ranks (a floor of 0 keeps it reported);
# - a dark face (< 60) is a reported condition in EXPERIMENT_PROTOCOL_V1 §8, not an exclusion; only
#   faces too dark to judge direction (< 45) are rejected;
# - eye_px >= 12 = extractor v2 min_eye_width_px; the camera was fixed in every clip (corner change
#   <= 0.7), so the camera limits only guard against a moved camera;
# - audio: no clip was clipped and speech sat >= 23 dB over noise; quiet clips can be turned up,
#   so only near-silent sound is rejected.
LIMITS = {
    "n1_min_both_hands_pct": 0.0,
    "n1_min_wrists_pct": 80.0,
    "n2_min_face_pct": 90.0,
    "n2_min_eyes_pct": 70.0,
    "n2_min_face_grey": 45.0,
    "n2_min_eye_px": 12.0,
    "max_camera_shift": 2.0,
    "max_camera_jumps_pct": 5.0,
    "audio_min_lufs": -45.0,
    "audio_max_clipped_pct": 0.1,
    "audio_min_snr_db": 20.0,
}
CAMERA_JUMP_GREY = 4.0      # one 0.5 s step counts as a camera jump above this corner change
THUMB_W, THUMB_H, THUMB_FPS = 160, 90, 2
RMS_FRAME_S = 0.05

ITEMS_PER_SPEAKER = 3
SET_SIZE = 45               # 3 batches of 15: the offline labeller loads exactly 15 clips per kit
BATCH_SIZE = 15
BUDGET_MIN_S, BUDGET_MAX_S = 40 * 60, 60 * 60
BLIND_PREFIX = "SV01"       # blind ids SV01-01 ... (labeller pattern ^[A-Z]{2}[0-9]{2}-[0-9]{2}$)
DEFAULT_SEED = 20261127

TABLE_COLUMNS = ["t_s", "l_hand_ok", "r_hand_ok", "n1_obs", "face_ok", "n2_obs", "face_illum",
                 "eye_l_w_px", "eye_r_w_px"]
METRIC_KEYS = ["both_hands_pct", "wrists_pct", "face_pct", "eyes_pct", "face_grey", "eye_px",
               "camera_shift", "camera_jumps_pct", "loudness_lufs", "clipped_pct", "noise_db", "snr_db"]


class ScreenError(Exception):
    """The set cannot be built as asked; nothing further is written."""


# ---------------------------------------------------------------- measures (pure, tested)

def _pct(mask: pd.Series) -> float:
    return round(100.0 * float(mask.mean()), 1) if len(mask) else math.nan


def _median(values: pd.Series) -> float:
    values = values.dropna()
    return round(float(values.median()), 1) if len(values) else math.nan


def table_metrics(table: pd.DataFrame, start_s: float, end_s: float) -> dict:
    """Hand, face and eye coverage of the feature-table rows inside [start_s, end_s)."""
    rows = table[(table["t_s"] >= start_s) & (table["t_s"] < end_s)]
    found = lambda col: rows[col].fillna(0).astype(float) > 0
    face = rows[found("face_ok")]
    return {
        "rows": len(rows),
        "both_hands_pct": _pct(found("l_hand_ok") & found("r_hand_ok")),
        "wrists_pct": _pct(rows["n1_obs"] == 2),
        "face_pct": _pct(found("face_ok")),
        "eyes_pct": _pct(rows["n2_obs"] == 2),
        "face_grey": _median(face["face_illum"]),
        "eye_px": _median(rows[["eye_l_w_px", "eye_r_w_px"]].max(axis=1)),
    }


def corner_shift(frames: np.ndarray) -> dict:
    """Camera-motion indicator from grey thumbnails (n, h, w): see camera_shift in the module doc."""
    if frames.ndim != 3 or len(frames) < 2:
        return {"camera_shift": math.nan, "camera_jumps_pct": math.nan}
    h, w = frames.shape[1:]
    top = frames[:, : h // 4].astype(np.float32)

    def step_change(region: np.ndarray) -> np.ndarray:
        centred = region - region.mean(axis=(1, 2), keepdims=True)
        return np.abs(np.diff(centred, axis=0)).mean(axis=(1, 2))

    shift = np.minimum(step_change(top[:, :, : w // 5]), step_change(top[:, :, w - w // 5:]))
    return {"camera_shift": round(float(np.median(shift)), 2),
            "camera_jumps_pct": round(100.0 * float(np.mean(shift > CAMERA_JUMP_GREY)), 1)}


def audio_levels(samples: np.ndarray, rate: int) -> dict:
    """Clipping and noise from int16 samples shaped (n, channels)."""
    if samples.ndim != 2 or len(samples) < int(rate * RMS_FRAME_S):
        return {"clipped_pct": math.nan, "noise_db": math.nan, "snr_db": math.nan}
    clipped = (np.abs(samples.astype(np.int32)) >= 32767).any(axis=1)
    mono = samples.astype(np.float64).mean(axis=1) / 32768.0
    frame = int(rate * RMS_FRAME_S)
    n = len(mono) // frame
    rms = np.sqrt(np.mean(mono[: n * frame].reshape(n, frame) ** 2, axis=1))
    db = 20.0 * np.log10(np.maximum(rms, 1e-10))
    noise, speech = float(np.percentile(db, 10)), float(np.percentile(db, 95))
    return {"clipped_pct": round(100.0 * float(clipped.mean()), 3), "noise_db": round(noise, 1),
            "snr_db": round(speech - noise, 1)}


def parse_loudness(ffmpeg_stderr: str) -> float:
    """Integrated loudness (LUFS) from the ebur128 summary at the end of ffmpeg's log."""
    found = re.findall(r"\bI:\s+(-?\d+(?:\.\d+)?) LUFS", ffmpeg_stderr)
    return float(found[-1]) if found else math.nan


# ---------------------------------------------------------------- judgement (pure, tested)

def _short(m: dict, key: str, limit: float, text: str) -> list[str]:
    """One reason if m[key] is missing or below the limit."""
    value = m.get(key, math.nan)
    if value is None or not value >= limit:
        return [f"{text} {value} < {limit:g}"]
    return []


def _over(m: dict, key: str, limit: float, text: str) -> list[str]:
    value = m.get(key, math.nan)
    if value is None or not value <= limit:
        return [f"{text} {value} > {limit:g}"]
    return []


def camera_reasons(m: dict, limits: dict = LIMITS) -> list[str]:
    return (_over(m, "camera_shift", limits["max_camera_shift"], "camera moves: corner change")
            + _over(m, "camera_jumps_pct", limits["max_camera_jumps_pct"], "camera jumps %"))


def n1_reasons(m: dict, limits: dict = LIMITS) -> list[str]:
    """Why a clip cannot be used for the hand layer; empty list = usable."""
    return (_short(m, "both_hands_pct", limits["n1_min_both_hands_pct"], "both hands found %")
            + _short(m, "wrists_pct", limits["n1_min_wrists_pct"], "both wrists seen %")
            + camera_reasons(m, limits))


def n2_reasons(m: dict, limits: dict = LIMITS) -> list[str]:
    """Why a clip cannot be used for the looking layer; empty list = usable."""
    return (_short(m, "face_pct", limits["n2_min_face_pct"], "face found %")
            + _short(m, "eyes_pct", limits["n2_min_eyes_pct"], "head + eyes found %")
            + _short(m, "face_grey", limits["n2_min_face_grey"], "dark face: grey")
            + _short(m, "eye_px", limits["n2_min_eye_px"], "eye too small: px")
            + camera_reasons(m, limits))


def audio_reasons(m: dict, limits: dict = LIMITS) -> list[str]:
    """Why the sound is not usable for annotators (speech helps place gesture spans)."""
    return (_short(m, "loudness_lufs", limits["audio_min_lufs"], "too quiet: LUFS")
            + _over(m, "clipped_pct", limits["audio_max_clipped_pct"], "clipped %")
            + _short(m, "snr_db", limits["audio_min_snr_db"], "noisy: speech over noise dB"))


def judge(metrics: pd.DataFrame, pilot_clips: set[str], qc_rejects: dict[str, str],
          limits: dict = LIMITS) -> pd.DataFrame:
    """Add pass/fail and reasons per layer, speaker role, pilot and QC flags."""
    out = metrics.copy()
    records = out.to_dict("records")
    for layer, rule in (("n1", n1_reasons), ("n2", n2_reasons), ("audio", audio_reasons)):
        reasons = [rule(r, limits) for r in records]
        out[f"{layer}_ok"] = [not r for r in reasons]
        out[f"{layer}_why"] = ["; ".join(r) for r in reasons]
    out["primary"] = out["participant_id"].isin(PRIMARY_POOL)
    out["pilot"] = out["clip_id"].isin(pilot_clips)
    out["qc_reject"] = out["clip_id"].map(qc_rejects).fillna("")
    out["quality"] = ((out["both_hands_pct"] + out["eyes_pct"]) / 2).round(1)
    out["usable"] = out["n1_ok"] & out["n2_ok"] & out["audio_ok"]
    return out


def exclusion(row: dict) -> str:
    """Why a clip may not enter the set ('' = eligible)."""
    if not row["primary"]:
        return "team speaker (never in a primary metric)"
    if row["pilot"]:
        return "already a pilot item"
    if row["qc_reject"]:
        return f"QC: {row['qc_reject']}"
    failed = [name for name in ("n1", "n2", "audio") if not row[f"{name}_ok"]]
    return ("fails " + ", ".join(failed)) if failed else ""


# ---------------------------------------------------------------- selection (pure, tested)

def _scenario_tier(scenario: str) -> int:
    if scenario == NATURAL:
        return 0
    return 1 if scenario in VARIETY else 2


def _pick(pool: pd.DataFrame, counts: Counter) -> dict:
    """Least-used scenario in the best tier available, then best quality, then clip id."""
    rows = pool.to_dict("records")
    best_tier = min(_scenario_tier(r["scenario"]) for r in rows if r["scenario"] != NATURAL)
    rows = [r for r in rows if r["scenario"] != NATURAL and _scenario_tier(r["scenario"]) == best_tier]
    return min(rows, key=lambda r: (counts[r["scenario"]], -r["quality"], r["clip_id"]))


def select_set(judged: pd.DataFrame, per_speaker: int = ITEMS_PER_SPEAKER, size: int = SET_SIZE,
               budget_max_s: float = BUDGET_MAX_S) -> pd.DataFrame:
    """Pick up to `size` eligible clips: per speaker the S01 window first, then induced clips that
    keep scenario counts even; speakers with the fewest eligible clips choose first. If a speaker
    has too few, the others fill the remaining places (fewest picked first). Order of the result
    = order picked; `slot` says why each one was taken."""
    eligible = judged[[exclusion(r) == "" for r in judged.to_dict("records")]]
    counts: Counter = Counter()
    picked: list[dict] = []

    def take(row: dict, slot: str) -> None:
        picked.append({**row, "slot": slot})
        counts[row["scenario"]] += 1

    speakers = eligible.groupby("participant_id").size().sort_index().sort_values(kind="stable").index
    for speaker in speakers:
        pool = eligible[eligible["participant_id"] == speaker]
        natural = pool[pool["scenario"] == NATURAL].sort_values(["quality", "clip_id"], ascending=[False, True])
        if len(natural):
            take(natural.iloc[0].to_dict(), "speaker: natural S01 window")
        while sum(p["participant_id"] == speaker for p in picked) < per_speaker:
            rest = pool[~pool["clip_id"].isin([p["clip_id"] for p in picked]) & (pool["scenario"] != NATURAL)]
            if rest.empty:
                break
            take(_pick(rest, counts), "speaker: scenario spread")

    while len(picked) < size:
        rest = eligible[~eligible["clip_id"].isin([p["clip_id"] for p in picked]) & (eligible["scenario"] != NATURAL)]
        if rest.empty:
            break
        have = Counter(p["participant_id"] for p in picked)
        fewest = min(have.get(s, 0) for s in rest["participant_id"].unique())
        rest = rest[[have.get(s, 0) == fewest for s in rest["participant_id"]]]
        take(_pick(rest, counts), "fill: speaker with fewest items")

    chosen = pd.DataFrame(picked[:size])
    while len(chosen) and chosen["window_s"].sum() > budget_max_s:
        chosen = chosen.iloc[:-1]
    return chosen.reset_index(drop=True)


def assign_blind_ids(n: int, seed: int, prefix: str = BLIND_PREFIX) -> list[str]:
    """Blind ids in a shuffled order, so the id says nothing about speaker, scenario or pick order."""
    if n > 99:
        raise ScreenError("one blind-id prefix holds at most 99 items")
    ids = [f"{prefix}-{i:02d}" for i in range(1, n + 1)]
    random.Random(seed).shuffle(ids)
    return ids


def kit_batches(order_rows: list[dict], batch_size: int = BATCH_SIZE) -> dict[tuple[str, int], list[str]]:
    """(annotator, batch number) -> blind ids in that annotator's own order, cut into batches."""
    batches: dict[tuple[str, int], list[str]] = {}
    for row in sorted(order_rows, key=lambda r: (r["annotator_id"], r["position"])):
        key = (row["annotator_id"], (row["position"] - 1) // batch_size + 1)
        batches.setdefault(key, []).append(row["blind_id"])
    return batches


def pass_counts(judged: pd.DataFrame) -> list[dict]:
    """Per criterion: clips passing, and primary speakers with at least 1 / 3 usable non-pilot clips."""
    primary = judged[judged["primary"]]
    free = primary[~primary["pilot"] & (primary["qc_reject"] == "")]
    rows = []
    for name, col in (("N1 hands", "n1_ok"), ("N2 face/eyes", "n2_ok"), ("audio", "audio_ok"),
                      ("all three", "usable")):
        per_speaker = free[free[col]].groupby("participant_id").size()
        rows.append({"criterion": name, "clips_all": int(judged[col].sum()), "clips_total": len(judged),
                     "clips_primary": int(primary[col].sum()), "primary_total": len(primary),
                     "speakers_ge1": int((per_speaker >= 1).sum()),
                     "speakers_ge3": int((per_speaker >= ITEMS_PER_SPEAKER).sum())})
    return rows


# ---------------------------------------------------------------- report

def _md_table(table: pd.DataFrame) -> list[str]:
    cells = table.astype(str).map(lambda v: v.replace("|", "/"))
    lines = ["| " + " | ".join(table.columns) + " |", "|" + "---|" * len(table.columns)]
    return lines + ["| " + " | ".join(row) + " |" for row in cells.values.tolist()]


def _ranking(judged: pd.DataFrame, title: str, sort_key: str, columns: list[str], ok: str, why: str) -> list[str]:
    ranked = judged.sort_values([ok, sort_key, "clip_id"], ascending=[False, False, True])
    ranked = ranked.assign(role=np.where(ranked["primary"], "", "team"), pilot=np.where(ranked["pilot"], "pilot", ""),
                           ok=np.where(ranked[ok], "pass", "REJECT"))
    shown = ranked[["clip_id", "participant_id", "scenario", "role", "pilot", *columns, "ok", why]]
    return ["", f"## {title}", "", *_md_table(shown.rename(columns={why: "reason for rejection"}))]


def write_report(path: Path, judged: pd.DataFrame, chosen: pd.DataFrame, seed: int) -> None:
    minutes = chosen["window_s"].sum() / 60 if len(chosen) else 0.0
    lines = [
        "# SC02 screening and labelling set (D-071) - PRIVATE, custodian only",
        "",
        (f"Date {today()} · research/screen_sc02.py · seed {seed} · feature tables extractor v2.0.0 · "
         "quality only, not labels; scenario ids only spread the sampling. Never give this file to annotators."),
        "",
        "## Limits (screening design values)", "",
        *_md_table(pd.DataFrame([{"limit": k, "value": v} for k, v in LIMITS.items()]
                                + [{"limit": "camera_jump_grey", "value": CAMERA_JUMP_GREY}])),
        "", "## Passing per criterion (speakers = primary pool, non-pilot, not QC-rejected clips)", "",
        *_md_table(pd.DataFrame(pass_counts(judged))),
        "", f"## Selected set: {len(chosen)} items, {minutes:.1f} min of video", "",
    ]
    if len(chosen):
        lines += ["Per speaker: " + ", ".join(f"{k} {v}" for k, v in chosen.groupby("participant_id").size().items()),
                  "", "Per scenario: " + ", ".join(f"{k} {v}" for k, v in chosen.groupby("scenario").size().items()),
                  "", *_md_table(chosen[["blind_id", "clip_id", "participant_id", "scenario", "window_rule",
                                         "offset_s", "end_s", "window_s", "slot", "quality"]])]
    lines += _ranking(judged, "N1 ranking (hands)", "both_hands_pct",
                      ["both_hands_pct", "wrists_pct", "camera_shift", "camera_jumps_pct"], "n1_ok", "n1_why")
    lines += _ranking(judged, "N2 ranking (face and eyes)", "eyes_pct",
                      ["face_pct", "eyes_pct", "face_grey", "eye_px", "camera_shift"], "n2_ok", "n2_why")
    lines += _ranking(judged, "Audio ranking", "snr_db",
                      ["loudness_lufs", "clipped_pct", "noise_db", "snr_db"], "audio_ok", "audio_why")
    excluded = judged.assign(why=[exclusion(r) for r in judged.to_dict("records")])
    lines += ["", "## Not eligible for the set", "", *_md_table(excluded[excluded["why"] != ""][["clip_id", "why"]])]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- local media (ffmpeg)

def _ffmpeg(args: list[str], binary: bool = False) -> subprocess.CompletedProcess:
    proc = subprocess.run([mm._tool("ffmpeg"), "-hide_banner", "-nostats", *args], check=False,
                          capture_output=True, timeout=3600)
    if proc.returncode != 0:
        raise ScreenError(f"ffmpeg failed: {proc.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return proc


def read_thumbnails(src: Path, start_s: float, end_s: float) -> np.ndarray:
    raw = _ffmpeg(["-v", "error", "-ss", f"{start_s:.3f}", "-i", str(src), "-t", f"{end_s - start_s:.3f}",
                   "-an", "-vf", f"fps={THUMB_FPS},scale={THUMB_W}:{THUMB_H},format=gray",
                   "-f", "rawvideo", "-"]).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, THUMB_H, THUMB_W)


def audio_stream(src: Path) -> tuple[int, int]:
    out = subprocess.run([mm._tool("ffprobe"), "-v", "error", "-select_streams", "a:0",
                          "-show_entries", "stream=sample_rate,channels", "-of", "json", str(src)],
                         check=True, capture_output=True, text=True).stdout
    stream = json.loads(out)["streams"][0]
    return int(stream["sample_rate"]), int(stream["channels"])


def measure_audio(src: Path, start_s: float, end_s: float) -> dict:
    window = ["-ss", f"{start_s:.3f}", "-i", str(src), "-t", f"{end_s - start_s:.3f}", "-vn", "-map", "0:a:0"]
    rate, channels = audio_stream(src)
    raw = _ffmpeg(["-v", "error", *window, "-f", "s16le", "-acodec", "pcm_s16le", "-"]).stdout
    samples = np.frombuffer(raw, dtype=np.int16).reshape(-1, channels)
    log = _ffmpeg([*window, "-af", "ebur128", "-f", "null", "-"]).stderr.decode("utf-8", "replace")
    return {"loudness_lufs": parse_loudness(log), **audio_levels(samples, rate)}


def clip_window(clip: dict, duration_s: float, onset_s: float | None) -> tuple[str, float, float]:
    rule = mm.SPEECH_WINDOW if clip["scenario"] == NATURAL else mm.FULL_CLIP
    offset, end = mm.window_for(rule, duration_s, onset_s)
    return rule, offset, end


def measure_clip(clip: dict, sc02_root: Path, features_dir: Path, onset_s: float | None) -> dict:
    src = sc02_root / clip["mp4_path"]
    duration = mm.probe_duration(src)
    rule, offset, end = clip_window(clip, duration, onset_s)
    table = pd.read_parquet(features_dir / f"{clip['clip_id']}.parquet", columns=TABLE_COLUMNS)
    row = {"clip_id": clip["clip_id"], "participant_id": clip["participant_id"], "group_id": clip["group_id"],
           "scenario": clip["scenario"], "mp4_path": clip["mp4_path"], "width": clip["actual_width"],
           "height": clip["actual_height"], "duration_s": duration, "window_rule": rule,
           "speech_onset_s": "" if onset_s is None else round(onset_s, 3),
           "offset_s": offset, "end_s": end, "window_s": round(end - offset, 3)}
    row |= table_metrics(table, offset, end)
    row |= corner_shift(read_thumbnails(src, offset, end))
    row |= measure_audio(src, offset, end)
    return row


# ---------------------------------------------------------------- files

def today() -> str:
    return dt.datetime.now(mm.BANGKOK).date().isoformat()


def read_private_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, comment="#", dtype=str, keep_default_na=False, encoding="utf-8-sig")


def read_pilot_clips(path: Path) -> set[str]:
    table = read_private_csv(path)
    column = "source_clip_id" if "source_clip_id" in table.columns else "clip_id"
    return set(table[column])


def read_qc_rejects(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    table = read_private_csv(path)
    return dict(zip(table["clip_id"], table["reason"]))


def write_table(path: Path, header: list[str], table: pd.DataFrame) -> None:
    rows = table.to_dict("records")
    mm.write_csv(path, header, list(table.columns), rows)


def private_header(name: str, what: str) -> list[str]:
    return [
        f"doc: Data/Research_Private/D071/sc02_set/{name} (PRIVATE - outside git) | date: {today()} | decisions: D-071",
        f"{what} Written by research/screen_sc02.py. Holds real clip ids: custodian only, never for annotators.",
        "Read with pandas.read_csv(path, comment=\"#\").",
    ]


# ---------------------------------------------------------------- stages

def load_clips(sc02_root: Path) -> list[dict]:
    """clips.csv rows with clip_id = file stem (the csv's own clip_id column is a uuid)."""
    clips = pd.read_csv(sc02_root / "clips.csv", dtype=str, encoding="utf-8-sig").to_dict("records")
    return [{**c, "clip_id": Path(c["filename"]).stem} for c in clips]


def stage_measure(args) -> None:
    from promptpres_shared.settings import pipeline_config
    clips = load_clips(args.sc02_root)
    cfg = pipeline_config()
    onsets = {}
    for clip in clips:   # Silero VAD one at a time, before the parallel ffmpeg work
        if clip["scenario"] == NATURAL:
            onsets[clip["clip_id"]] = mm.speech_onset(args.sc02_root / clip["mp4_path"], cfg)

    def one(clip: dict) -> dict:
        row = measure_clip(clip, args.sc02_root, args.features, onsets.get(clip["clip_id"]))
        print(f"{clip['clip_id']}: hands {row['both_hands_pct']}  eyes {row['eyes_pct']}  "
              f"cam {row['camera_shift']}  snr {row['snr_db']}", flush=True)
        return row

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(one, clips))
    table = pd.DataFrame(rows).sort_values("clip_id")
    write_table(args.out / "screen_metrics.csv",
                private_header("screen_metrics.csv", "Quality numbers per SC02 clip on its labelling window."), table)
    print(f"{len(table)} clips measured -> {args.out / 'screen_metrics.csv'}")


def judged_table(args) -> pd.DataFrame:
    metrics = pd.read_csv(args.out / "screen_metrics.csv", comment="#")
    return judge(metrics, read_pilot_clips(args.pilot), read_qc_rejects(args.out / "qc_exclude.csv"))


def stage_select(args) -> None:
    judged = judged_table(args)
    chosen = select_set(judged)
    if len(chosen) < SET_SIZE or chosen["window_s"].sum() < BUDGET_MIN_S:
        print(f"warning: only {len(chosen)} items / {chosen['window_s'].sum() / 60:.1f} min", file=sys.stderr)
    chosen["blind_id"] = assign_blind_ids(len(chosen), args.seed)
    chosen["layers"] = "N1;N2"
    keep = ["blind_id", "clip_id", "participant_id", "scenario", "mp4_path", "window_rule", "speech_onset_s",
            "offset_s", "end_s", "window_s", "layers", "slot", "both_hands_pct", "eyes_pct", "snr_db", "camera_shift"]
    write_table(args.out / "selection.csv",
                private_header("selection.csv", f"Picked items (seed {args.seed}) in pick order."), chosen[keep])
    write_report(args.out / "screen_report.md", judged, chosen, args.seed)
    print(f"{len(chosen)} items, {chosen['window_s'].sum() / 60:.1f} min -> {args.out}")


def stage_qc(args) -> None:
    """One contact sheet per speaker: each picked clip = a row of 3 frames (1/6, 1/2, 5/6 of the window)."""
    from PIL import Image, ImageDraw
    chosen = read_private_csv(args.out / "selection.csv")
    qc_dir = args.out / "qc_frames"
    qc_dir.mkdir(parents=True, exist_ok=True)
    for speaker, items in chosen.groupby("participant_id"):
        sheet = Image.new("RGB", (3 * 480, len(items) * 290), "white")
        for i, item in enumerate(items.to_dict("records")):
            start, end = float(item["offset_s"]), float(item["end_s"])
            for j, part in enumerate((1 / 6, 1 / 2, 5 / 6)):
                raw = _ffmpeg(["-v", "error", "-ss", f"{start + part * (end - start):.3f}",
                               "-i", str(args.sc02_root / item["mp4_path"]), "-frames:v", "1",
                               "-vf", "scale=480:270", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]).stdout
                sheet.paste(Image.frombytes("RGB", (480, 270), raw), (j * 480, i * 290 + 20))
            ImageDraw.Draw(sheet).text((4, i * 290 + 4), f"{item['blind_id']}  {item['clip_id']}", fill="black")
        sheet.save(qc_dir / f"{speaker}.jpg", quality=85)
    print(f"QC sheets -> {qc_dir}")


def order_and_time_csv(path: Path, blind_ids: list[str]) -> None:
    """Kit order file in the labeller's format (UTF-8 BOM, columns ลำดับ,คลิป,หมายเหตุ, CRLF)."""
    lines = ["ลำดับ,คลิป,หมายเหตุ"] + [f"{i},{b}," for i, b in enumerate(blind_ids, start=1)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\ufeff" + "\r\n".join(lines) + "\r\n", encoding="utf-8", newline="")


def _link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        os.link(src, dst)


def manifest_rows(chosen: pd.DataFrame, measured: dict[str, float]) -> list[dict]:
    rows = []
    for r in chosen.to_dict("records"):
        note = [f"window_rule={r['window_rule']}", f"slot={r['slot']}"]
        if r["speech_onset_s"]:
            note.append(f"speech_onset_s={float(r['speech_onset_s']):.3f}")
        rows.append({
            "blind_id": r["blind_id"], "source_clip_id": r["clip_id"], "participant_id": r["participant_id"],
            "is_team_member": "false", "source_media_path": r["mp4_path"],
            "source_offset_s": f"{float(r['offset_s']):.3f}", "source_end_s": f"{float(r['end_s']):.3f}",
            "masked_media_duration_s": f"{measured[r['blind_id']]:.3f}", "layers": r["layers"],
            "selection_reason": (f"screen pass: both hands {r['both_hands_pct']}%, head+eyes {r['eyes_pct']}%, "
                                 f"speech over noise {r['snr_db']} dB, camera {r['camera_shift']}"),
            "custodian_note": "; ".join(note)})
    return rows


def stage_cut(args) -> None:
    chosen = read_private_csv(args.out / "selection.csv")
    measured = {}
    for r in chosen.to_dict("records"):
        start, end = float(r["offset_s"]), float(r["end_s"])
        dst = args.out / "masked" / f"{r['blind_id']}.mp4"
        measured[r["blind_id"]] = mm.probe_duration(dst) if dst.exists() else mm.cut_masked(
            args.sc02_root / r["mp4_path"], dst, start, end)
        if abs(measured[r["blind_id"]] - (end - start)) > mm.DURATION_TOLERANCE_S:
            raise ScreenError(f"{r['blind_id']}: masked duration {measured[r['blind_id']]} vs planned {end - start:.3f}")
        print(f"{r['blind_id']}  offset {start:8.3f}  end {end:8.3f}  masked {measured[r['blind_id']]:7.3f}", flush=True)
    mm.write_csv(args.out / "sc02_set_v1.csv", manifest_header(args.seed), mm.TEMPLATE_COLUMNS,
                 manifest_rows(chosen, measured))
    orders = mm.annotator_orders(list(chosen["blind_id"]), args.seed)
    mm.write_csv(args.out / "sc02_set_v1_annotator_order.csv", order_header(args.seed), mm.ORDER_COLUMNS, orders)
    for (annotator, batch), ids in kit_batches(orders).items():
        kit = args.out / "kits" / f"{annotator}_batch{batch}"
        order_and_time_csv(kit / f"{annotator}_order_and_time.csv", ids)
        for b in ids:
            _link(args.out / "masked" / f"{b}.mp4", kit / "clips" / f"{b}.mp4")
        if args.practice.exists():
            _link(args.practice, kit / "practice" / args.practice.name)
    print(f"{len(chosen)} masked clips, manifest, order and kits -> {args.out}")


def manifest_header(seed: int) -> list[str]:
    return [
        (f"doc: Data/Research_Private/D071/sc02_set/sc02_set_v1.csv (PRIVATE - outside git) | version: v1.0 | "
         f"date: {today()} | decisions: D-071"),
        ("implementation: SC02 screened labelling set cut by research/screen_sc02.py (make_masked_media.cut_masked) "
         "from selection.csv; no labels exist yet."),
        ("CUSTODIAN KEY: this file maps blind ids to clip ids and must NOT be given to annotators "
         "(clip ids contain the scenario code)."),
        ("Annotators receive masked/<blind_id>.mp4 only (exact re-encode, audio kept, metadata stripped) in the "
         f"shuffled order of sc02_set_v1_annotator_order.csv (seed {seed}), in kits of 15. Scenario IDs are never labels."),
        ("Time: annotators label seconds from 0 of the masked file; source_start_s = source_offset_s + start_s "
         "(EXPERIMENT_PROTOCOL_V1 §4.4). masked_media_duration_s = ffprobe format duration of the masked file."),
        ("Window: full_clip = offset 0 to clip duration; speech_onset+30s;60s = offset speech onset + 30 s, end "
         "min(offset + 60 s, duration) (D-069 S01 rule)."),
        "selection_reason = screening numbers (recording quality only, not labels); see screen_report.md.",
        ("Read with pandas.read_csv(path, comment=\"#\"). source_media_path is relative to "
         "Data/Collector/SC02_dataset_20261022/DEV_train_validation (env PROMPTPRES_SC02)."),
    ]


def order_header(seed: int) -> list[str]:
    return [
        (f"doc: Data/Research_Private/D071/sc02_set/sc02_set_v1_annotator_order.csv (PRIVATE - outside git) | "
         f"date: {today()} | decisions: D-071"),
        (f"Shuffled clip order per annotator. seed: {seed} (random.Random(seed); one shuffle of the sorted blind ids "
         f"per annotator, in the order A1, A2, A3). Kits: positions 1-15 = batch1, 16-30 = batch2, 31-45 = batch3."),
        "Holds blind ids only (no clip id, scenario or participant); each annotator may receive their own rows.",
        "Read with pandas.read_csv(path, comment=\"#\").",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("stage", choices=["measure", "select", "qc", "cut"])
    parser.add_argument("--sc02-root", type=Path, default=Path(os.environ.get("PROMPTPRES_SC02", mm.DEFAULT_SC02)))
    parser.add_argument("--features", type=Path, default=DEFAULT_FEATURES)
    parser.add_argument("--pilot", type=Path, default=DEFAULT_PILOT)
    parser.add_argument("--practice", type=Path, default=DEFAULT_PRACTICE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args(argv)
    if args.out.resolve().is_relative_to(REPO):
        print("stopped: the output folder must be outside the repository (real clip ids)", file=sys.stderr)
        return 1
    stage = {"measure": stage_measure, "select": stage_select, "qc": stage_qc, "cut": stage_cut}[args.stage]
    try:
        stage(args)
    except (ScreenError, mm.MaskingError) as exc:
        print(f"stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
