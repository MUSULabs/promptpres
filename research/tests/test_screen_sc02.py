"""Tests for research/screen_sc02.py (D-071 SC02 screening, custodian tool).

Run from the repository root:  python -m pytest research/tests -q
All tables, frames and sounds here are invented; no real clip, speaker, path or media.
"""
import math
import re

import numpy as np
import pandas as pd
import pytest

from research import screen_sc02 as sc

# ---------------------------------------------------------------- feature-table coverage

def synthetic_table(n: int = 100) -> pd.DataFrame:
    """10 fps rows: left hand found on every row, right hand on even rows, face on 90%, eyes on 80%."""
    t = np.arange(n) / 10
    return pd.DataFrame({
        "t_s": t,
        "l_hand_ok": 1, "r_hand_ok": (np.arange(n) % 2 == 0).astype(int),
        "n1_obs": np.where(np.arange(n) < 70, 2, 1),
        "face_ok": np.where(np.arange(n) < 90, 1.0, np.nan),
        "n2_obs": np.where(np.arange(n) < 80, 2, 0),
        "face_illum": np.where(np.arange(n) < 90, 80.0, np.nan),
        "eye_l_w_px": 20.0, "eye_r_w_px": np.where(np.arange(n) < 50, 30.0, np.nan),
    })


def test_table_metrics_whole_table():
    m = sc.table_metrics(synthetic_table(), 0.0, 10.0)
    assert m == {"rows": 100, "both_hands_pct": 50.0, "wrists_pct": 70.0, "face_pct": 90.0,
                 "eyes_pct": 80.0, "face_grey": 80.0, "eye_px": 25.0}


def test_table_metrics_window_is_half_open():
    m = sc.table_metrics(synthetic_table(), 2.0, 5.0)
    assert m["rows"] == 30 and m["face_pct"] == 100.0 and m["eye_px"] == 30.0


def test_table_metrics_empty_window_is_nan_and_fails():
    m = sc.table_metrics(synthetic_table(), 50.0, 60.0)
    assert m["rows"] == 0 and math.isnan(m["both_hands_pct"])
    assert sc.n1_reasons({**m, "camera_shift": 0.0, "camera_jumps_pct": 0.0})


# ---------------------------------------------------------------- camera motion

def test_still_camera_and_light_change_give_no_shift():
    rng = np.random.default_rng(1)
    base = rng.integers(0, 255, size=(90, 160)).astype(np.uint8)
    frames = np.stack([np.clip(base.astype(int) + k, 0, 255).astype(np.uint8) for k in (0, 0, 20, 20)])
    m = sc.corner_shift(frames[:, :, :])
    assert m["camera_shift"] < 1.0 and m["camera_jumps_pct"] == 0.0


def test_person_in_one_corner_is_not_camera_motion():
    rng = np.random.default_rng(2)
    base = rng.integers(0, 255, size=(90, 160)).astype(np.uint8)
    frames = np.stack([base] * 5)
    for k in range(5):            # something moves in the top-left corner only
        frames[k, :20, :30] = rng.integers(0, 255, size=(20, 30))
    assert sc.corner_shift(frames)["camera_shift"] == 0.0


def test_panning_camera_moves_both_corners():
    rng = np.random.default_rng(3)
    wide = rng.integers(0, 255, size=(90, 260)).astype(np.uint8)
    frames = np.stack([wide[:, 10 * k: 10 * k + 160] for k in range(6)])
    m = sc.corner_shift(frames)
    assert m["camera_shift"] > sc.LIMITS["max_camera_shift"] and m["camera_jumps_pct"] == 100.0
    assert sc.camera_reasons(m)


def test_corner_shift_needs_two_frames():
    assert math.isnan(sc.corner_shift(np.zeros((1, 90, 160), np.uint8))["camera_shift"])


# ---------------------------------------------------------------- audio

def tone_with_gaps(rate: int = 8000, amp: float = 0.3, noise: float = 0.001) -> np.ndarray:
    rng = np.random.default_rng(4)
    t = np.arange(rate * 4) / rate
    speech = amp * np.sin(2 * np.pi * 220 * t) * ((t % 1.0) < 0.5)   # 0.5 s tone, 0.5 s gap
    x = speech + noise * rng.standard_normal(len(t))
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


def test_audio_levels_speech_over_noise():
    m = sc.audio_levels(tone_with_gaps()[:, None], 8000)
    assert m["clipped_pct"] == 0.0
    assert -62 < m["noise_db"] < -58          # 0.001 RMS noise = -60 dBFS
    assert m["snr_db"] > 40 and not sc.audio_reasons({**m, "loudness_lufs": -30.0})


def test_audio_levels_counts_clipping_in_any_channel():
    left = tone_with_gaps(amp=0.3)
    right = left.copy()
    right[:400] = 32767
    m = sc.audio_levels(np.stack([left, right], axis=1), 8000)
    assert m["clipped_pct"] == pytest.approx(100 * 400 / len(left), abs=0.01)
    assert any("clipped" in r for r in sc.audio_reasons({**m, "loudness_lufs": -30.0}))


def test_noisy_or_quiet_audio_is_rejected():
    m = sc.audio_levels(tone_with_gaps(noise=0.1)[:, None], 8000)
    reasons = sc.audio_reasons({**m, "loudness_lufs": -55.0})
    assert any("noisy" in r for r in reasons) and any("quiet" in r for r in reasons)


def test_parse_loudness_reads_the_summary():
    log = ("[Parsed_ebur128_0] t: 1.0 M: -30.0 S: -31.0 I: -29.0 LUFS LRA: 0 LU\n"
           "  Integrated loudness:\n    I:         -27.4 LUFS\n    Threshold: -37.6 LUFS\n")
    assert sc.parse_loudness(log) == -27.4
    assert math.isnan(sc.parse_loudness("no summary"))


# ---------------------------------------------------------------- judgement and selection

GOOD = {"both_hands_pct": 90.0, "wrists_pct": 100.0, "face_pct": 100.0, "eyes_pct": 95.0, "face_grey": 90.0,
        "eye_px": 30.0, "camera_shift": 0.5, "camera_jumps_pct": 0.0, "loudness_lufs": -30.0,
        "clipped_pct": 0.0, "noise_db": -70.0, "snr_db": 30.0}


def test_reasons_name_each_failed_limit():
    assert not sc.n1_reasons(GOOD) and not sc.n2_reasons(GOOD) and not sc.audio_reasons(GOOD)
    bad = {**GOOD, "wrists_pct": 10.0, "face_grey": 40.0, "eye_px": float("nan")}
    assert sc.n1_reasons(bad) == ["both wrists seen % 10.0 < 80"]
    assert not sc.n1_reasons({**GOOD, "both_hands_pct": 0.0})     # hand model lost, wrists in frame
    assert [r.split(":")[0] for r in sc.n2_reasons(bad)] == ["dark face", "eye too small"]


def clip(speaker: str, scenario: str, take: int = 1, window_s: float = 65.0, **changes) -> dict:
    cid = f"X{speaker}_{scenario}_T{take}"
    return {"clip_id": cid, "participant_id": speaker, "scenario": scenario, "window_rule": "full_clip",
            "offset_s": 0.0, "end_s": window_s, "window_s": window_s, **GOOD, **changes}


def synthetic_pool() -> pd.DataFrame:
    rows = []
    for s in ("P02", "P03", "P04", "P05"):
        rows.append(clip(s, "S01", window_s=60.0))
        rows += [clip(s, sc_id) for sc_id in ("S06", "S08", "S09", "S12", "S10")]
    rows.append(clip("P18", "S01", window_s=60.0))                       # team speaker
    rows.append(clip("P05", "S07", wrists_pct=40.0))                     # fails N1
    rows[0]["eyes_pct"] = 10.0                                           # P02 S01 fails N2
    return pd.DataFrame(rows)


def test_judge_marks_team_pilot_qc_and_failures():
    judged = sc.judge(synthetic_pool(), pilot_clips={"XP03_S01_T1"}, qc_rejects={"XP04_S06_T1": "blurred"})
    why = dict(zip(judged["clip_id"], [sc.exclusion(r) for r in judged.to_dict("records")]))
    assert why["XP18_S01_T1"].startswith("team speaker")
    assert why["XP03_S01_T1"] == "already a pilot item"
    assert why["XP04_S06_T1"] == "QC: blurred"
    assert why["XP02_S01_T1"] == "fails n2" and why["XP05_S07_T1"] == "fails n1"
    assert why["XP05_S01_T1"] == ""


def test_select_set_spreads_speakers_and_scenarios():
    judged = sc.judge(synthetic_pool(), pilot_clips={"XP03_S01_T1"}, qc_rejects={})
    chosen = sc.select_set(judged, per_speaker=3, size=12)
    assert len(chosen) == 12 and chosen["clip_id"].is_unique
    assert chosen.groupby("participant_id").size().to_dict() == {"P02": 3, "P03": 3, "P04": 3, "P05": 3}
    assert "P18" not in set(chosen["participant_id"]) and "XP03_S01_T1" not in set(chosen["clip_id"])
    natural = set(chosen.loc[chosen["scenario"] == "S01", "participant_id"])
    assert natural == {"P04", "P05"}                       # P02 S01 fails N2, P03 S01 is a pilot item
    induced = chosen[chosen["scenario"] != "S01"].groupby("scenario").size()
    assert set(induced.index) <= set(sc.VARIETY) and induced.max() - induced.min() <= 1


def test_select_set_fills_from_other_speakers_and_keeps_budget():
    rows = [clip("P02", s) for s in ("S06", "S08", "S09", "S12", "S07", "S10")] + [clip("P03", "S06")]
    judged = sc.judge(pd.DataFrame(rows), set(), {})
    chosen = sc.select_set(judged, per_speaker=2, size=5)
    assert chosen.groupby("participant_id").size().to_dict() == {"P02": 4, "P03": 1}
    assert set(chosen["slot"]) == {"speaker: scenario spread", "fill: speaker with fewest items"}
    assert len(sc.select_set(judged, per_speaker=2, size=5, budget_max_s=200)) == 3


def test_pass_counts_by_criterion():
    judged = sc.judge(synthetic_pool(), set(), {})
    counts = {r["criterion"]: r for r in sc.pass_counts(judged)}
    assert counts["N1 hands"]["clips_all"] == 25 and counts["N1 hands"]["clips_total"] == 26
    assert counts["all three"]["speakers_ge3"] == 4


# ---------------------------------------------------------------- blind ids, kits, report

def test_blind_ids_are_shuffled_reproducible_and_labeller_shaped():
    ids = sc.assign_blind_ids(45, seed=7)
    assert ids == sc.assign_blind_ids(45, seed=7) and ids != sorted(ids)
    assert sorted(ids) == [f"SV01-{i:02d}" for i in range(1, 46)]
    assert all(re.fullmatch(r"[A-Z]{2}[0-9]{2}-[0-9]{2}", b) for b in ids)
    with pytest.raises(sc.ScreenError):
        sc.assign_blind_ids(100, seed=7)


def test_kit_batches_follow_each_annotators_order():
    orders = sc.mm.annotator_orders(sc.assign_blind_ids(45, seed=7), seed=7)
    batches = sc.kit_batches(orders)
    assert sorted(batches) == [(a, b) for a in ("A1", "A2", "A3") for b in (1, 2, 3)]
    assert all(len(v) == 15 for v in batches.values())
    a1 = [r["blind_id"] for r in orders if r["annotator_id"] == "A1"]
    assert batches[("A1", 2)] == a1[15:30]


def test_order_and_time_csv_matches_labeller_format(tmp_path):
    path = tmp_path / "A2_batch1" / "A2_order_and_time.csv"      # kit folder does not exist yet
    sc.order_and_time_csv(path, ["SV01-03", "SV01-01"])
    assert path.read_bytes().startswith("\ufeff".encode())
    assert path.read_bytes().decode("utf-8-sig") == "ลำดับ,คลิป,หมายเหตุ\r\n1,SV01-03,\r\n2,SV01-01,\r\n"


def test_report_lists_every_rejection(tmp_path):
    judged = sc.judge(synthetic_pool(), {"XP03_S01_T1"}, {})
    chosen = sc.select_set(judged, per_speaker=3, size=12)
    chosen["blind_id"] = sc.assign_blind_ids(len(chosen), seed=7)
    sc.write_report(tmp_path / "r.md", judged, chosen, seed=7)
    text = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "12 items" in text and "head + eyes found % 10.0 < 70" in text
    assert "XP05_S07_T1 | fails n1" in text and "already a pilot item" in text


def test_main_refuses_output_inside_the_repository():
    assert sc.main(["select", "--out", str(sc.REPO / "data" / "x")]) == 1
