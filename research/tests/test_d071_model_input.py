"""End-to-end input tests with invented register rows, review exports and extractor data."""
import csv
import json
from dataclasses import replace

import pytest
import yaml

from research.collector_intake import READING_SCENARIO, read_register
from research.model import experiment
from research.model.__main__ import CONFIG, main
from research.model.d071 import load_d071
from research.model.report import cohorts
from research.model.speakers import field_take
from research.model.synthetic import examples
from research.model.windows import build_windows
from research.s3.data import load_clips

MANUAL = "ANNOTATION_MANUAL_N1_N2_V1.1"
URL = "https://storage.googleapis.com/mediapipe-models/{0}_landmarker/{0}_landmarker{1}/float16/1/{0}_landmarker{1}.task"


def landmark_models(pose="_full"):
    return [{"file": f"{name}.task", "sha256": f"{name}{variant}".ljust(64, "0"), "url": URL.format(name, variant)}
            for name, variant in (("pose", pose), ("hand", ""), ("face", ""))]


def save_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    return path


def save_records(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


@pytest.fixture
def field(tmp_path):
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) | {
        "protocol_version": "D071-test", "manual_version": MANUAL, "primary_speakers": 1}
    main_rows, register, gold = [], [], []
    sources = ["N01_T0_01", "N01_T1_01", "G01_P02_S01_T01"]
    for i, source in enumerate(sources):
        blind = f"ZZ01-0{i + 1}"
        speaker = "N01" if i < 2 else "P02"
        row = {"blind_id": blind, "source_clip_id": source, "participant_id": speaker, "is_team_member": "false",
                   "source_offset_s": 0, "source_end_s": 16, "masked_media_duration_s": 16}
        meta = {"feature_set_sha256": "invented-set", "source": {"sha256": "invented-media"},
                "models": landmark_models()}
        clip = examples(cfg)[1]
        clip.frames.to_parquet(tmp_path / f"{source}.parquet")
        (tmp_path / f"{source}.meta.json").write_text(json.dumps(meta))
        if i < 2:
            main_rows.append(row)
            register.append({"clip_id": source, "speaker_id": speaker, "take": f"T{i}", "split": "main", "team_member": False,
                                 "consent_paper_signed": True, "time_scale": 1, "duration_s": 16, "mp4_sha256": "invented-media"})
        else:
            save_csv(tmp_path / "supplement.csv", [row])
        if i == 1:
            continue
        for layer, spans in clip.spans.items():
            label = spans[0]["final_label"]
            span = {"blind_id": blind, "tier": "GOLD_MANUAL", "layer": layer, "label_source": "manual", "manual_version": MANUAL,
                        "created_at": "2026-11-29T00:00:00Z", "start_s": 0, "end_s": 16, "ambiguous": False, "final_label": label}
            ids = [f"{blind}-{layer}-{r}" for r in ("A1", "A2")]
            gold.extend(span | {"annotation_id": aid, "reviewer_id": r, "record_role": "independent"}
                        for aid, r in zip(ids, ("A1", "A2")))
            gold.append(span | {"annotation_id": f"{blind}-{layer}-c", "reviewer_id": "A3", "record_role": "consensus",
                                    "consensus_basis": "agreed", "source_annotation_ids": ids})
    draft = {"clip_id": sources[1], "annotation_id": "q1", "scope": "span", "layer": "N1_function", "start_s": 2, "end_s": 4,
                 "draft_label": "GESTURE", "flags": [], "format": "promptpres-cue-draft-v1", "tier": "DRAFT_CUE",
                 "label_source": "cue_derived", "verified": False}
    review = {"clip_id": sources[1], "annotation_id": "r1", "format": "promptpres-cue-review-v1", "tier": "CUE_REVIEWED",
                  "label_source": "cue_derived", "source_annotation_id": "q1", "original_draft": draft, "verified": True,
                  "reviewer_id": "A1", "manual_version": MANUAL, "reviewed_at": "2026-11-29T00:00:00Z", "layer": "N1_function",
                  "review_action": "accepted", "start_s": 2, "end_s": 4, "final_label": "GESTURE", "final_flags": []}
    (tmp_path / "drafts").mkdir()
    save_records(tmp_path / "drafts/N01_cue_draft.jsonl", [draft])
    save_records(tmp_path / "review.jsonl", [review])
    save_csv(tmp_path / "register.csv", register)
    save_csv(tmp_path / "main.csv", main_rows)
    save_csv(tmp_path / "map.csv", [{"source_id": "N01", "speaker_key": "P02"}])
    save_records(tmp_path / "gold.jsonl", gold)
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg))
    return cfg, review, register


def load(path, cfg, mapping=None):
    return load_d071(path / "main.csv", [path / "gold.jsonl"], path, cfg, register_path=path / "register.csv",
                     reviews=[path / "review.jsonl"], sc02_manifest=path / "supplement.csv",
                     mapping={"N01": "P02"} if mapping is None else mapping)[0]


def test_reading_t0_keeps_gold_and_enters_reading_cohort(tmp_path, field):
    cfg, _, register = field
    save_csv(tmp_path / "register.csv", [
        row | {"scenario_version": READING_SCENARIO,
               "speech_mode": "read_baseline" if row["take"] == "T0" else "read_cued"}
        for row in register
    ])
    baseline, cued, sc02 = load(tmp_path, cfg)
    assert (baseline.natural, baseline.label_source, baseline.speech_mode) == (False, "GOLD_MANUAL", "read_baseline")
    assert cued.speech_mode == "read_cued" and sc02.natural
    windows = build_windows([baseline, cued], "N1_function", 1, cfg)
    groups = dict(cohorts(windows))
    assert groups["natural"].empty
    assert set(groups["read_baseline"]["clip"]) == {baseline.key}
    assert set(groups["read_cued"]["clip"]) == {cued.key}
    assert len(groups["reading"]) == len(windows)


def test_join_real_export_shapes_and_cli(tmp_path, field):
    cfg, _, _ = field
    clips = load(tmp_path, cfg)
    assert [c.speaker for c in clips] == ["P02"] * 3
    assert [(c.collection, c.natural) for c in clips] == [("D071", True), ("D071", False), ("SC02", True)]
    hand = build_windows([clips[1]], "N1_function", 1, cfg)
    assert list(hand.loc[hand.state == "eligible", "start_s"]) == [2, 2.5, 3]
    assert hand.loc[hand.start_s == 1.5, "state"].item() == "unreviewed"
    assert build_windows([clips[1]], "N2_direction", 1, cfg).empty
    args = {"--d071-manifest": "main.csv", "--labels": "gold.jsonl", "--features": ".", "--register": "register.csv",
            "--speaker-map": "map.csv", "--sc02-manifest": "supplement.csv", "--cue-reviews": "review.jsonl",
            "--config": "config.yaml", "--out": "out"}
    assert main([value for k, file in args.items() for value in (k, str(tmp_path / file))]) == 0
    report = json.loads((tmp_path / "out/report.json").read_text())
    assert report["dataset"] == "d071"
    assert "pose.task=pose_landmarker_full@" in report["inputs"]["landmark_models"]
    assert "landmark_models" not in report["inputs"]["visual_cue_review"]
    assert report["inputs"]["visual_cue_review"]["changed_or_rejected_fraction"] == 0
    assert report["layers"]["N1_function"]["status"] == "descriptive_only"


def test_t0_and_sc02_from_owner_reviewed_auto_labels(tmp_path, field):
    # D-076: no GOLD at all; the main T0 and the SC02 clip come from complete reviews of frozen proposals.
    cfg, _, _ = field
    drafts, reviews = [], []
    for clip, end in (("N01_T0_01", 16), ("ZZ01-03", 16)):
        for layer, label in (("N1_function", "GESTURE"), ("N2_direction", "CAMERA_REGION")):
            draft = {"format": "promptpres-auto-draft-v1", "annotation_id": f"{clip}-{layer}", "clip_id": clip,
                     "layer": layer, "start_s": 0, "end_s": end, "draft_label": label, "confidence": 0.9, "check": False,
                     "check_reason": None, "scope": "span", "flags": [], "tier": "DRAFT_AUTO",
                     "label_source": "model_proposed", "verified": False}
            drafts.append(draft)
            reviews.append({"format": "promptpres-auto-review-v1", "tier": "AUTO_REVIEWED", "clip_id": clip,
                            "manual_version": MANUAL, "annotation_id": f"{clip}-{layer}-r", "reviewer_id": "A1",
                            "reviewed_at": "2026-12-03T00:00:00Z", "source_annotation_id": draft["annotation_id"],
                            "original_draft": draft, "label_source": "model_proposed", "verified": True,
                            "layer": layer, "review_action": "accepted", "start_s": 0, "end_s": end,
                            "final_label": label, "final_flags": [], "ambiguous": False})
    save_records(tmp_path / "auto_drafts.jsonl", drafts)
    save_records(tmp_path / "auto_reviews.jsonl", reviews)
    clips, _, summary = load_d071(
        tmp_path / "main.csv", [], tmp_path, cfg, register_path=tmp_path / "register.csv",
        reviews=[tmp_path / "review.jsonl", tmp_path / "auto_reviews.jsonl"], mapping={"N01": "P02"},
        sc02_manifest=tmp_path / "supplement.csv", auto_drafts=[tmp_path / "auto_drafts.jsonl"])
    assert [c.label_source for c in clips] == ["AUTO_REVIEWED", "CUE_REVIEWED", "AUTO_REVIEWED"]
    assert summary["auto_label_review"]["actions"] == {"accepted": 4}
    with pytest.raises(ValueError, match="frozen auto-label drafts"):
        load_d071(tmp_path / "main.csv", [], tmp_path, cfg, register_path=tmp_path / "register.csv",
                  reviews=[tmp_path / "review.jsonl", tmp_path / "auto_reviews.jsonl"], mapping={"N01": "P02"},
                  sc02_manifest=tmp_path / "supplement.csv")
    # A pilot SC02 clip that already has three-rater labels keeps them; its owner review is an audit only.
    with pytest.raises(ValueError, match="audit only"):
        load_d071(tmp_path / "main.csv", [tmp_path / "gold.jsonl"], tmp_path, cfg, register_path=tmp_path / "register.csv",
                  reviews=[tmp_path / "review.jsonl", tmp_path / "auto_reviews.jsonl"], mapping={"N01": "P02"},
                  sc02_manifest=tmp_path / "supplement.csv", auto_drafts=[tmp_path / "auto_drafts.jsonl"])


def test_sc02_gold_keeps_its_own_manual_version(tmp_path, field):
    cfg, _, _ = field
    gold = [json.loads(line) for line in (tmp_path / "gold.jsonl").read_text().splitlines()]
    save_records(tmp_path / "gold.jsonl", [r | {"manual_version": "ANNOTATION_MANUAL_N1_N2_V1.0"}
                                           if r["blind_id"] == "ZZ01-03" else r for r in gold])
    with pytest.raises(ValueError):
        load(tmp_path, cfg)
    assert load(tmp_path, cfg | {"sc02_manual_version": "ANNOTATION_MANUAL_N1_N2_V1.0"})[2].label_source == "GOLD_MANUAL"


@pytest.mark.parametrize(("group", "ok"), [("G8", True), ("G9", False), ("G09", False)])
def test_sc02_group_names_without_padding(tmp_path, field, group, ok):
    # The real SC02 set names one group "G8"; the team group G09 must stay out however it is written.
    cfg, _, _ = field
    source = f"{group}_P02_S01_T01"
    for ext in (".parquet", ".meta.json"):
        (tmp_path / f"G01_P02_S01_T01{ext}").rename(tmp_path / f"{source}{ext}")
    rows = list(csv.DictReader((tmp_path / "supplement.csv").open(encoding="utf-8")))
    save_csv(tmp_path / "supplement.csv", [r | {"source_clip_id": source} for r in rows])
    if ok:
        assert load(tmp_path, cfg)[2].collection == "SC02"
    else:
        with pytest.raises(ValueError, match="inconsistent screened SC02 clip"):
            load(tmp_path, cfg)


@pytest.mark.parametrize("change", [{"verified": False}, {"manual_version": "old"}, {"start_s": 2.5},
                                    {"original_draft": {}}, {"final_flags": ["holding_notes"]}])
def test_unverified_or_mismatched_cue_rejected(tmp_path, field, change):
    cfg, review, _ = field
    save_records(tmp_path / "review.jsonl", [review | change])
    with pytest.raises(ValueError):
        load(tmp_path, cfg)


def test_visual_reader_accepts_added_audio_in_same_export(tmp_path, field):
    cfg, review, _ = field
    sound = review | {"annotation_id": "extra", "layer": "S3_voice", "label_source": "manual",
                      "source_annotation_id": None, "original_draft": None, "review_action": "added",
                      "reason": "heard in the recording", "final_label": "FILLER"}
    save_records(tmp_path / "review.jsonl", [review, sound])
    assert len(load(tmp_path, cfg)[1].spans["N1_function"]) == 1


@pytest.mark.parametrize("models", [landmark_models("_lite"), None])
def test_pose_lite_and_full_never_mix(tmp_path, field, models):
    # D-089: lite and full share feature_set_sha256, so the model files must be checked on their own.
    cfg, _, _ = field
    path = tmp_path / "N01_T1_01.meta.json"
    meta = json.loads(path.read_text())
    path.write_text(json.dumps(meta | {"models": models} if models else {k: v for k, v in meta.items() if k != "models"}))
    with pytest.raises(ValueError, match="pose_landmarker_lite.*N01_T1_01" if models else "landmark model files"):
        load(tmp_path, cfg)


def test_extractor_must_read_the_registered_recording(tmp_path, field):
    cfg, _, _ = field
    meta = tmp_path / "N01_T0_01.meta.json"
    meta.write_text(json.dumps({"source": {"sha256": "different-media"}, "feature_set_sha256": "invented-set"}))
    with pytest.raises(ValueError, match="registered MP4"):
        load(tmp_path, cfg)


@pytest.mark.parametrize("change", [{"split": "pilot"}, {"split": "practice"}, {"team_member": True},
                                    {"time_scale": 0.05}, {"consent_paper_signed": False}])
def test_ineligible_field_recording_refused(tmp_path, field, change):
    cfg, _, register = field
    register[0].update(change)
    save_csv(tmp_path / "register.csv", register)
    with pytest.raises(ValueError, match="main take"):
        load(tmp_path, cfg)


def test_missing_identity_and_mismatched_audio_take(tmp_path, field):
    cfg, _, _ = field
    with pytest.raises(ValueError, match="confirm identity"):
        load(tmp_path, cfg, mapping={})
    audio = save_csv(tmp_path / "audio.csv", [{"clip_id": "N01_T0_01", "speaker_id": "N01", "take": "scripted"}])
    events = save_csv(tmp_path / "events.csv", [{"clip_id": "N01_T0_01", "criterion": "S3", "start_s": "", "end_s": ""}])
    with pytest.raises(ValueError, match="take type"):
        load_clips(audio, events, [], {"N01": "P02"}, register=read_register(tmp_path / "register.csv"))


def test_field_loso_excludes_every_alias_of_test_person(tmp_path, field, monkeypatch):
    cfg = field[0] | {"inner_folds": 2, "primary_speakers": 4, "window_s": [1.0], "minimum_coverage": None}
    primary = [replace(c, collection="D071") for c in examples(cfg)]
    supplement = [replace(primary[0], key="same-person-old-clip", collection="SC02"),
                  replace(primary[0], key="additional-training-person", speaker="extra", collection="SC02")]
    monkeypatch.setitem(experiment.VARIANTS, "N1_function", ("majority",))
    predictions, folds = experiment.run_layer(primary + supplement, "N1_function", cfg)
    assert set(predictions["collection"]) == {"D071"}
    assert len(folds) == 4
    assert all(f["speaker"] not in f["training_speakers"] and "extra" in f["training_speakers"] for f in folds)


@pytest.mark.parametrize("speaker", ["N01", "N15", "N16", "N29", "N30"])
def test_main_ids_reach_n30(speaker):
    # D-075: the main set grew from N01-N15 to at most N01-N30.
    source = f"{speaker}_T1_01"
    row = {"speaker_id": speaker, "take": "T1", "split": "main", "team_member": "False",
           "consent_paper_signed": "True", "time_scale": "1"}
    assert field_take(source, speaker, {source: row}, {speaker: speaker}) == "T1"


@pytest.mark.parametrize("speaker", ["N00", "N31", "N91"])
def test_ids_outside_main_range_refused(speaker):
    source = f"{speaker}_T1_01"
    row = {"speaker_id": speaker, "take": "T1", "split": "main", "team_member": "False",
           "consent_paper_signed": "True", "time_scale": "1"}
    with pytest.raises(ValueError, match="expected a non-team"):
        field_take(source, speaker, {source: row}, {speaker: speaker})