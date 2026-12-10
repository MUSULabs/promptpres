"""Tests for research/sc02_extra.py (D-086 SV02 picks, custodian tool).

Run from the repository root:  python -m pytest research/tests -q
All tables and clips here are invented; no real clip, speaker, path or media.
"""
import math
from collections import Counter
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from research import sc02_extra as ex


def metric_row(clip, speaker="P02", scenario="S06", **over):
    row = {"clip_id": clip, "participant_id": speaker, "scenario": scenario, "both_hands_pct": 90.0,
           "wrists_pct": 100.0, "face_pct": 100.0, "eyes_pct": 100.0, "face_grey": 70.0, "eye_px": 20.0,
           "camera_shift": 0.5, "camera_jumps_pct": 0.0, "loudness_lufs": -30.0, "clipped_pct": 0.0,
           "snr_db": 30.0}
    return row | over


def test_eligible_reasons():
    metrics = pd.DataFrame([
        metric_row("G01_P02_S06_T01"),
        metric_row("G09_P18_S06_T01", speaker="P18"),
        metric_row("G01_P02_S08_T01"),
        metric_row("G01_P02_S09_T01"),
        metric_row("G01_P02_S10_T01"),
        metric_row("G01_P02_S01_T01", scenario="S01"),
        metric_row("G01_P02_S12_T01", wrists_pct=10.0),
    ])
    judged = ex.eligible(metrics, pilot={"G01_P02_S08_T01"}, used={"G01_P02_S09_T01"}, rater={"G01_P02_S10_T01"})
    why = dict(zip(judged["clip_id"], judged["exclusion"]))
    assert why == {"G01_P02_S06_T01": "", "G09_P18_S06_T01": "team speaker",
                   "G01_P02_S08_T01": "pilot (PV01)", "G01_P02_S09_T01": "already in SV01",
                   "G01_P02_S10_T01": "rater clip (6-criteria evaluation)",
                   "G01_P02_S01_T01": "S01 already used for this speaker", "G01_P02_S12_T01": "fails n1"}


def test_class_weights_rare_heavier_and_unobservable_zero():
    w = ex.class_weights({"REST_OR_HOLD": 0.7, "ADAPTOR_MANIPULATION": 0.05, "UNOBSERVABLE": 0.1, "NEW": 0.0})
    assert w["ADAPTOR_MANIPULATION"] > w["REST_OR_HOLD"] > 0
    assert w["UNOBSERVABLE"] == 0.0
    assert w["NEW"] == pytest.approx(-math.log(ex.MIN_SHARE))


def test_label_shares_and_weighted_share():
    records = [{"clip_id": "a", "layer": "N1_function", "draft_label": "REST_OR_HOLD", "start_s": 0, "end_s": 30},
               {"clip_id": "a", "layer": "N1_function", "draft_label": "GESTURE", "start_s": 30, "end_s": 40}]
    shares = ex.label_shares(records)
    assert shares["a"]["N1_function"] == Counter({"REST_OR_HOLD": 30, "GESTURE": 10})
    pooled = ex.pooled_shares(shares)
    assert pooled["N1_function"]["GESTURE"] == pytest.approx(0.25)
    assert ex.weighted_share(shares["a"]["N1_function"], {"REST_OR_HOLD": 0.0, "GESTURE": 2.0}) == pytest.approx(0.5)
    assert ex.weighted_share(Counter(), {}) == 0.0


def test_feature_signals_use_seen_rows_only():
    table = pd.DataFrame({"n1_obs": [2, 2, 2, 0], "n2_obs": [2, 2, 2, 2],
                          "l_wr_speed": [1.0, 3.0, 5.0, 99.0], "r_wr_speed": [1.0, 3.0, 5.0, 99.0],
                          "yaw": [-10.0, 0.0, 10.0, 20.0]})
    s = ex.feature_signals(table)
    assert s["hand_motion"] == 3.0
    assert s["head_turn"] == pytest.approx(np.quantile([-10, 0, 10, 20], 0.9) - np.quantile([-10, 0, 10, 20], 0.1),
                                           abs=0.01)


def test_score_and_shortlist_cap_per_speaker():
    rows = pd.DataFrame({"clip_id": [f"c{i}" for i in range(6)], "participant_id": ["P02"] * 4 + ["P03", "P04"],
                         "n1_rare": [5, 4, 3, 2, 0, 1], "n2_rare": [5, 4, 3, 2, 0, 1],
                         "hand_motion": [6, 5, 4, 3, 1, 2], "head_turn": [6, 5, 4, 3, 1, 2]})
    scored = ex.score_table(rows)
    assert list(scored["clip_id"][:2]) == ["c0", "c1"] and scored["score"].iloc[0] == 1.0
    short = ex.shortlist(scored, size=4, per_speaker=2)
    assert list(short["clip_id"]) == ["c0", "c1", "c5", "c4"]


def test_check_picks():
    candidates = {f"c{i}": {"participant_id": "P02" if i < 3 else "P03"} for i in range(5)}
    ok = pd.DataFrame({"clip_id": ["c0", "c3"], "reason": ["hands move", "looks aside"]})
    ex.check_picks(ok, candidates)
    for bad, message in [
        (pd.DataFrame({"clip_id": ["c0", "c1", "c2"], "reason": ["x"] * 3}), "more than 2"),
        (pd.DataFrame({"clip_id": ["c9"], "reason": ["x"]}), "not candidates"),
        (pd.DataFrame({"clip_id": ["c0", "c0"], "reason": ["x", "y"]}), "twice"),
        (pd.DataFrame({"clip_id": ["c0"], "reason": [""]}), "reason"),
        (pd.DataFrame({"clip_id": [], "reason": []}), "no rows"),
    ]:
        with pytest.raises(ex.ExtraError, match=message):
            ex.check_picks(bad, candidates)
    with pytest.raises(ex.ExtraError, match="limit"):
        ex.check_picks(ok, candidates, limit=1)


def test_blind_ids_shuffled_and_complete():
    ids = ex.blind_ids(12, 1)
    assert sorted(ids) == [f"SV02-{i:02d}" for i in range(1, 13)]
    assert ids != sorted(ids) and ids == ex.blind_ids(12, 1)


def test_keep_reviewed_drops_only_unreviewed_supplement_rows():
    rows = [{"blind_id": b} for b in ("PV01-01", "SV01-01", "SV01-02", "SV02-01", "SV02-02")]
    keep, drop = ex.keep_reviewed(rows, {"SV01-02", "SV02-01"})
    assert [r["blind_id"] for r in keep] == ["PV01-01", "SV01-02", "SV02-01"]
    assert drop == ["SV01-01", "SV02-02"]


def test_cut_runs_once(tmp_path):
    (tmp_path / "sc02_set_v2.csv").write_text("x", encoding="utf-8")
    args = SimpleNamespace(out=tmp_path, runner_v1=tmp_path / "sc02_runner_v1.csv")
    with pytest.raises(ex.ExtraError, match="cut runs once"):
        ex.stage_cut(args)


def test_prune_refuses_to_overwrite(tmp_path):
    (tmp_path / "sc02_runner_v2_locked.csv").write_text("x", encoding="utf-8")
    args = SimpleNamespace(runner_v1=tmp_path / "sc02_runner_v1.csv", reviews=tmp_path)
    with pytest.raises(ex.ExtraError, match="already exists"):
        ex.stage_prune(args)
