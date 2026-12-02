"""D-076: three-annotator consensus, speaker-disjoint proposals, auto-label review format, field jobs."""
import json

import numpy as np
import pandas as pd
import pytest

from research import field_workflow, sc02_consensus
from research.autolabel import core
from research.model.d071 import _review_spans
from research.validate_labels import validate

MANUAL = "ANNOTATION_MANUAL_N1_N2_V1.1"


def independent(reviewer, layer, spans, blind="ZZ01-01"):
    return [{"annotation_id": f"{blind}-{reviewer}-{layer[:2]}{i}", "blind_id": blind, "tier": "GOLD_MANUAL",
             "record_role": "independent", "label_source": "manual", "reviewer_id": reviewer,
             "manual_version": "ANNOTATION_MANUAL_N1_N2_V1.0", "created_at": "2026-11-29T00:00:00Z",
             "layer": layer, "start_s": s, "end_s": e, "final_label": label, "ambiguous": amb}
            for i, (s, e, label, amb) in enumerate(spans)]


def test_three_annotator_consensus_majority_and_tie():
    layer = "N1_function"
    records = (independent("A1", layer, [(0, 4, "GESTURE", False), (4, 10, "REST_OR_HOLD", False)])
               + independent("A2", layer, [(0, 5, "GESTURE", False), (5, 10, "REST_OR_HOLD", False)])
               + independent("A3", layer, [(0, 4, "GESTURE", False), (4, 7, "UNOBSERVABLE", False),
                                           (7, 10, "ADAPTOR_MANIPULATION", False)]))
    out = sc02_consensus.consensus_for(records, "ZZ01-01", layer, 10.0, "2026-12-03T00:00:00Z")
    pieces = [(r["start_s"], r["end_s"], r["final_label"], r["consensus_basis"], r["ambiguous"]) for r in out]
    assert pieces[0] == (0, 4, "GESTURE", "agreed", False)
    # 4-5: A1 REST, A2 GESTURE, A3 UNOBS -> no majority -> ambiguous
    assert pieces[1][2:] == ("GESTURE", "adjudicated", True)
    # 5-10: two of three say REST
    assert all(p[2] == "REST_OR_HOLD" and p[3] == "adjudicated" and not p[4] for p in pieces[2:])
    assert out[-1]["end_s"] == 10
    assert all(r["adjudicator_id"] == "A1" for r in out if r["consensus_basis"] == "adjudicated")
    manifest = {"ZZ01-01": {"masked_media_duration_s": 10, "source_offset_s": 0, "source_end_s": 10}}
    assert not [p for p in validate(records + out, manifest) if p.layer == layer]


def test_proposals_never_use_the_target_speaker(monkeypatch):
    seen = []

    class Model:
        classes_ = np.array(["GESTURE", "REST_OR_HOLD"])

        def predict_proba(self, x):
            return np.tile([0.7, 0.3], (len(x), 1))

    def fake_fit(train, layer, config):
        seen.append(set(train["speaker"]))
        return Model(), ["f"]

    monkeypatch.setattr(core, "fit", fake_fit)
    train = pd.DataFrame({"speaker": ["P01", "P02", "P03"], "state": "eligible", "label": "GESTURE", "f": 0.0})
    target = pd.DataFrame({"clip": ["a", "b"], "speaker": ["P01", "P02"], "start_s": [0.0, 0.0],
                           "end_s": [1.0, 1.0], "f": [0.0, 0.0]})
    out = core.predict_without_speaker(train, target, "N1_function", {})
    assert seen == [{"P02", "P03"}, {"P01", "P03"}]
    assert list(out.columns[-2:]) == ["p:GESTURE", "p:REST_OR_HOLD"]


def test_spans_tile_the_clip_and_flag_rare_or_unsure():
    probs = np.array([[0.9, 0.1]] * 6 + [[0.2, 0.8]] + [[0.55, 0.45]] * 4)
    spans = core.spans_for(probs, ["GESTURE", "ADAPTOR_MANIPULATION"], 5.4)
    assert [s["label"] for s in spans] == ["GESTURE"]  # a 0.5 s run folds into its neighbour
    assert (spans[0]["start_s"], spans[-1]["end_s"]) == (0, 5.4)
    assert core.check_reason("N1_function", {"label": "ADAPTOR_MANIPULATION", "confidence": 0.99}, 0.5) == "rare_class"
    assert core.check_reason("N1_function", {"label": "GESTURE", "confidence": 0.4}, 0.5) == "low_confidence"
    assert core.check_reason("N1_function", {"label": "GESTURE", "confidence": 0.6}, 0.5) is None


def test_calibration_reaches_target_on_unflagged_time():
    rows = ([{"confidence": 0.95, "rare": False, "correct": True}] * 9
            + [{"confidence": 0.95, "rare": False, "correct": False}]
            + [{"confidence": 0.5, "rare": False, "correct": False}] * 10)
    assert core.calibrate(rows) == 0.55
    assert core.calibrate([{"confidence": 0.99, "rare": False, "correct": False}]) == 1.01


def auto_pair():
    draft = {"format": "promptpres-auto-draft-v1", "annotation_id": "SV01-01-a1001", "clip_id": "SV01-01",
             "layer": "N1_function", "start_s": 0.0, "end_s": 8.0, "draft_label": "GESTURE", "confidence": 0.9,
             "check": False, "check_reason": None, "scope": "span", "flags": [], "tier": "DRAFT_AUTO",
             "label_source": "model_proposed", "verified": False}
    review = {"format": "promptpres-auto-review-v1", "tier": "AUTO_REVIEWED", "clip_id": "SV01-01",
              "manual_version": MANUAL, "annotation_id": "SV01-01_A1_auto1", "reviewer_id": "A1",
              "reviewed_at": "2026-12-03T00:00:00Z", "source_annotation_id": draft["annotation_id"],
              "original_draft": draft, "label_source": "model_proposed", "verified": True, "layer": "N1_function",
              "review_action": "modified", "reason": "hands still", "start_s": 0.0, "end_s": 8.0,
              "final_label": "REST_OR_HOLD", "final_flags": [], "ambiguous": True}
    return draft, review


def test_auto_review_keeps_ambiguity_and_needs_verification():
    draft, review = auto_pair()
    spans = _review_spans([review], [draft], "SV01-01", 8.0, MANUAL, kind="auto")
    assert spans["N1_function"] == [{"start_s": 0.0, "end_s": 8.0, "final_label": "REST_OR_HOLD", "ambiguous": True}]
    for change in ({"verified": False}, {"format": "promptpres-cue-review-v1"}, {"label_source": "cue_derived"}):
        with pytest.raises(ValueError):
            _review_spans([review | change], [draft], "SV01-01", 8.0, MANUAL, kind="auto")
    with pytest.raises(ValueError):  # a cue review path never accepts auto-label reviews
        _review_spans([review], [draft], "SV01-01", 8.0, MANUAL)


def status(speaker, split="main"):
    clips = [{"clip_id": f"{speaker}_{take}_0{rep}", "take": take, "rep": str(rep), "duration_s": "60",
              "webm_sha256": f"{speaker}{take}{rep}"} for take, rep in field_workflow.SLOT_ORDER]
    return {"speaker_id": speaker, "split": split, "team_member": False, "previous_sha256": None, "clips": clips}


@pytest.mark.parametrize(("speaker", "audit"), [("N01", False), ("N03", True), ("N08", True), ("N10", False)])
def test_t0_goes_to_owner_review_and_audit_speakers_get_two_independent(tmp_path, speaker, audit):
    (tmp_path / ".blind-key").write_text("secret", encoding="utf-8")
    packet = tmp_path / "sha"
    jobs = field_workflow.plan_jobs(packet, status(speaker))
    t0 = [(j["role"], j["reviewer"]) for j in jobs if j["slot"][0] == "T0"]
    assert ("ตรวจป้ายร่างอัตโนมัติ", "A1") in t0
    visual = sorted(r for role, r in t0 if role == "มือและสายตา")
    assert visual == (["A2", "A3"] if audit else [])
    auto = next(j for j in jobs if j["kind"] == "auto")
    assert auto["file"] == f"{speaker}_T0_01_A1_auto_reviewed.jsonl" and auto["manual_version"] == MANUAL


def test_restamp_refuses_once_any_label_came_back(tmp_path):
    packet = tmp_path / "sha"
    packet.mkdir()
    (tmp_path / "returns").mkdir()
    (tmp_path / "returns" / "x.json.receipt.json").write_text(json.dumps({}), encoding="utf-8")
    with pytest.raises(ValueError, match="ส่งคืน"):
        field_workflow.restamp(packet, "ffmpeg")

def test_cue_windows_train_only_inside_one_cue(monkeypatch):
    # Windows across a cue change or into a gap between cues carry the speaker's reaction, not the cue.
    table = pd.DataFrame({"clip": "c", "speaker": "N01", "start_s": [0.0, 0.5, 1.5, 2.5], "end_s": [1.0, 1.5, 2.5, 3.5],
                          "label": "GESTURE", "state": "eligible", "label_source": "DRAFT_CUE"})
    monkeypatch.setattr(core, "build_windows", lambda *a: table.copy())
    spans = {"N1_function": [{"start_s": 0, "end_s": 1.2, "final_label": "GESTURE", "ambiguous": False},
                             {"start_s": 1.2, "end_s": 3.0, "final_label": "GESTURE", "ambiguous": False}]}
    clip = core.Clip("c", "N01", False, 0.0, 4.0, None, spans, "DRAFT_CUE", "D071")
    out = core.window_table([clip], "N1_function", 1.0, {}, {"N01": "P05"})
    assert list(out["state"]) == ["eligible", "transition", "eligible", "transition"]
    assert set(out["speaker"]) == {"P05"}


def test_speaker_links_ignore_rows_that_keep_the_same_id(tmp_path):
    from research.autolabel.__main__ import _links

    path = tmp_path / "id_map.csv"
    path.write_text("source_id,speaker_key\n# N91,\nN01,N01\nN03,P05\n", encoding="utf-8")
    assert _links(path) == {"N03": "P05"}
