"""D-082: the A2/A3 audit consensus and the comparisons, on synthetic returned results."""
import json

import pytest

from research import field_audit, sc02_consensus
from research import field_workflow as workflow
from research.validate_labels import validate

MANUAL = "ANNOTATION_MANUAL_N1_N2_V1.1"
BLIND = "D071-AAAAAAAAAAAA"


def independent(reviewer, layer, spans, blind=BLIND):
    return [{"annotation_id": f"{blind}-{reviewer}-{layer[:2]}{i}", "blind_id": blind, "tier": "GOLD_MANUAL",
             "record_role": "independent", "label_source": "manual", "reviewer_id": reviewer,
             "manual_version": MANUAL, "created_at": "2026-12-05T00:00:00Z",
             "layer": layer, "start_s": s, "end_s": e, "final_label": label, "ambiguous": amb}
            for i, (s, e, label, amb) in enumerate(spans)]


def draft_and_accept(clip, layer, i, start, end, label):
    draft = {"format": "promptpres-auto-draft-v1", "annotation_id": f"{clip}-a{i}", "clip_id": clip, "layer": layer,
             "start_s": start, "end_s": end, "draft_label": label, "confidence": 0.9, "check": False,
             "check_reason": None, "scope": "span", "flags": [], "tier": "DRAFT_AUTO",
             "label_source": "model_proposed", "verified": False}
    review = {"format": "promptpres-auto-review-v1", "tier": "AUTO_REVIEWED", "clip_id": clip,
              "manual_version": MANUAL, "annotation_id": f"{clip}_A1_auto{i}", "reviewer_id": "A1",
              "reviewed_at": "2026-12-05T00:00:00Z", "source_annotation_id": draft["annotation_id"],
              "original_draft": draft, "label_source": "model_proposed", "verified": True, "layer": layer,
              "review_action": "accepted", "reason": "", "start_s": start, "end_s": end, "final_label": label,
              "final_flags": [], "ambiguous": False}
    return draft, review


def write_speaker(field_root, speaker, *, returned=True):
    packet = field_root / speaker / "sha"
    results = packet / "workflow" / "results"
    results.mkdir(parents=True)
    (field_root / speaker / "current.json").write_text(json.dumps({"sha256": "sha"}), encoding="utf-8")
    (packet / "status.json").write_text(json.dumps({"speaker_id": speaker, "status": "ready"}), encoding="utf-8")
    clip = f"{speaker}_T0_01"
    workflow.write_csv(results / "manifest_PRIVATE.csv", workflow.MANIFEST_FIELDS, [{
        "blind_id": BLIND, "source_clip_id": clip, "participant_id": speaker, "is_team_member": "false",
        "source_offset_s": 0, "source_end_s": 8, "masked_media_duration_s": 8, "mp4_sha256": "x", "webm_sha256": "y",
        "speech_mode": ""}])
    if not returned:
        return
    records = (independent("A2", "N1_function", [(0, 4, "GESTURE", False), (4, 8, "REST_OR_HOLD", False)])
               + independent("A3", "N1_function", [(0, 4, "GESTURE", False), (4, 6, "REST_OR_HOLD", False),
                                                    (6, 8, "ADAPTOR_MANIPULATION", False)])
               + independent("A2", "N2_direction", [(0, 8, "CAMERA_REGION", False)])
               + independent("A3", "N2_direction", [(0, 2, "CAMERA_REGION", True), (2, 8, "CAMERA_REGION", False)]))
    (results / "independent.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    pairs = [draft_and_accept(clip, "N1_function", 1, 0.0, 8.0, "GESTURE"),
             draft_and_accept(clip, "N2_direction", 2, 0.0, 8.0, "CAMERA_REGION")]
    (results / "auto_drafts.jsonl").write_text("".join(json.dumps(d) + "\n" for d, _ in pairs), encoding="utf-8")
    (results / "auto_reviewed.jsonl").write_text("".join(json.dumps(r) + "\n" for _, r in pairs), encoding="utf-8")


def test_two_rater_rule_any_ambiguity_and_disagreement_are_ambiguous():
    layer = "N1_function"
    records = (independent("A2", layer, [(0, 4, "GESTURE", False), (4, 8, "REST_OR_HOLD", True)])
               + independent("A3", layer, [(0, 2, "GESTURE", False), (2, 8, "REST_OR_HOLD", False)]))
    out = sc02_consensus.consensus_for(records, BLIND, layer, 8.0, "2026-12-05T00:00:00Z", reviewer_id="A1",
                                       adjudicator_id="A1", rule_note=field_audit.RULE, ambiguous_if="any")
    pieces = [(r["start_s"], r["end_s"], r["consensus_basis"], r["ambiguous"]) for r in out]
    assert pieces == [(0, 2, "agreed", False), (2, 4, "adjudicated", True), (4, 8, "agreed", True)]
    # The pilot rule (two supporters) would have kept 4-8 as a clean label.
    pilot = sc02_consensus.consensus_for(records, BLIND, layer, 8.0, "2026-12-05T00:00:00Z")
    assert pilot[-1]["ambiguous"] is False
    manifest = {BLIND: {"masked_media_duration_s": 8, "source_offset_s": 0, "source_end_s": 8}}
    assert not validate(records + out, manifest)


def test_audit_report_compares_reviewed_labels_with_the_pair(tmp_path):
    field_root = tmp_path / "field_reading"
    write_speaker(field_root, "N03")
    result = field_audit.build(field_root, ["N03"])
    report = result["report"]
    assert report["status"] == "ครบ" and report["clips"] == 1
    n1 = report["layers"]["N1_function"]["ambiguous_excluded"]
    assert n1["A2~A3"]["all"]["n_bins"] == 16 and n1["A2~A3"]["all"]["percent_agreement"] == pytest.approx(0.75)
    # 6-8 s is ambiguous in the consensus, so the owner's GESTURE is scored on 0-6 s only: 8 of 12 bins agree.
    assert n1["reviewed~consensus"]["all"]["n_bins"] == 12
    assert n1["reviewed~consensus"]["all"]["percent_agreement"] == pytest.approx(8 / 12)
    assert n1["proposal~reviewed"]["all"]["percent_agreement"] == pytest.approx(1.0)
    n2 = report["layers"]["N2_direction"]
    assert n2["consensus_seconds"] == {"agreed": 6.0, "ambiguous": 2.0}
    # "All bins" compares people only; an ambiguous consensus piece has no real label to compare against.
    assert "reviewed~consensus" not in n2["all_bins"] and n2["all_bins"]["A2~A3"]["all"]["n_bins"] == 16
    assert {r["reviewer_id"] for r in result["consensus"]} == {"A0"}
    assert "N03" in n1["A2~A3"] and field_audit.markdown(report).startswith("# ชุดตรวจ D-082 · สถานะ: ครบ")


def test_audit_refuses_a_missing_speaker_unless_practice(tmp_path):
    field_root = tmp_path / "field_reading"
    write_speaker(field_root, "N03")
    write_speaker(field_root, "N08", returned=False)
    with pytest.raises(ValueError, match="ยังไม่ครบ"):
        field_audit.build(field_root, ["N03", "N08"])
    practice = field_audit.build(field_root, ["N03", "N08"], allow_partial=True)["report"]
    assert practice["status"].startswith("ยังไม่ครบ") and practice["speakers"] == ["N03"]
    assert any("N08" in item for item in practice["missing"])


def test_audit_command_writes_private_outputs(tmp_path):
    field_root = tmp_path / "field_reading"
    write_speaker(field_root, "N03")
    out = tmp_path / "audit" / "v1"
    assert field_audit.main(["--field-root", str(field_root), "--out", str(out), "--speakers", "N03"]) == 0
    assert {path.name for path in out.iterdir()} == {"consensus.jsonl", "manifest.csv", "report.json", "report.md"}
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["status"] == "ครบ"
    with pytest.raises(ValueError, match="already exists"):
        field_audit.main(["--field-root", str(field_root), "--out", str(out), "--speakers", "N03"])
