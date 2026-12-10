"""D-082: the post-hoc audit-cohort score uses the same windows under both truths."""
import pandas as pd
import pytest

from research.model import audit_cohort

BLIND = "D071-AAAAAAAAAAAA"
CONFIG = {"label_map": {"N1_function": {}, "N2_direction": {}}}


def consensus(start, end, label, ambiguous):
    return {"record_role": "consensus", "blind_id": BLIND, "layer": "N1_function", "start_s": start, "end_s": end,
            "final_label": label, "ambiguous": ambiguous}


def test_same_windows_scored_against_reviewed_and_consensus_truth():
    predicted = ["GESTURE"] * 4 + ["REST_OR_HOLD"] * 4
    rows = pd.DataFrame([{"clip": BLIND, "speaker": "P10", "layer": "N1_function", "model": "m", "start_s": s,
                          "end_s": s + 1.0, "label": "GESTURE", "state": "eligible", "prediction": p,
                          "abstained": False} for s, p in zip(range(8), predicted)])
    truth = [consensus(0, 4, "GESTURE", False), consensus(4, 6, "REST_OR_HOLD", False),
             consensus(6, 8, "REST_OR_HOLD", True)]
    result = audit_cohort.build(rows, truth, CONFIG)["layers"]["N1_function"]
    assert result["windows_both"] == 6 and result["windows_consensus_eligible"] == 6
    model = result["models"]["m"]
    # Reviewed truth says GESTURE everywhere: F1 GESTURE = 2*4/(6+4) = 0.8, the other three classes 0.
    assert model["reviewed_truth"]["macro_f1"] == pytest.approx(0.8 / 4)
    # Consensus truth matches every prediction on 0-6 s: GESTURE and REST_OR_HOLD F1 = 1.
    assert model["consensus_truth"]["macro_f1"] == pytest.approx(2 / 4)
    assert model["truths_agree"] == pytest.approx(4 / 6)
    assert result["status"] == "evaluated"
    assert audit_cohort.build(rows, truth, CONFIG)["layers"]["N2_direction"]["status"].startswith("no audit")


def test_main_clips_are_matched_by_source_clip_id(tmp_path):
    # The runner names a main D-071 clip by its source clip id; the consensus carries the blind id.
    source = "N03_T0_01"
    rows = pd.DataFrame([{"clip": source, "speaker": "N03", "layer": "N1_function", "model": "m", "start_s": s,
                          "end_s": s + 1.0, "label": "GESTURE", "state": "eligible", "prediction": "GESTURE",
                          "abstained": False} for s in range(4)])
    truth = [consensus(0, 4, "GESTURE", False)]
    assert audit_cohort.build(rows, truth, CONFIG)["layers"]["N1_function"]["status"].startswith("no audit")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(f"blind_id,source_clip_id,source_offset_s\n{BLIND},{source},0\n", encoding="utf-8")
    result = audit_cohort.build(rows, truth, CONFIG, audit_cohort.clip_keys(manifest))["layers"]["N1_function"]
    assert result["status"] == "evaluated" and result["windows_both"] == 4


def test_clip_keys_refuse_a_clip_that_does_not_start_at_zero(tmp_path):
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(f"blind_id,source_clip_id,source_offset_s\n{BLIND},N03_T0_01,2.5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="whole takes"):
        audit_cohort.clip_keys(manifest)
