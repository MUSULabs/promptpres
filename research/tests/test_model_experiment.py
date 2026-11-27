"""Research model preparation tests use invented data only."""
import json

import numpy as np
import pandas as pd
import pytest
import yaml

from research.agreement_report import LAYERS
from research.model.__main__ import CONFIG, main
from research.model.compare import decide
from research.model.experiment import BASELINES, VARIANTS, family, uses_all_features
from research.model.report import clip_intervals, paired_interval
from research.model.speakers import load_speaker_map, merge_speakers
from research.model.synthetic import examples
from research.model.windows import build_windows, feature_names, load_gold, window_label


@pytest.fixture
def config():
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8")) | {"primary_speakers": 2}


def test_labels_use_strict_majority_and_exclude_ambiguity():
    spans = [{"start_s": 0, "end_s": 0.5, "final_label": "GESTURE", "ambiguous": False},
             {"start_s": 0.5, "end_s": 1.0, "final_label": "REST_OR_HOLD", "ambiguous": False}]
    assert window_label(spans, 0, 1, {}) == (None, "transition")
    assert window_label(spans, 0, 1, {"GESTURE": "REST_OR_HOLD"}) == ("REST_OR_HOLD", "eligible")
    assert window_label(spans, 0, 0.5, {}) == ("GESTURE", "eligible")
    spans[1]["ambiguous"] = True
    assert window_label(spans, 0, 0.6, {}) == (None, "ambiguous")


def test_windows_use_source_offset_and_eye_features_are_absent_from_head_only(config):
    clip = examples(config)[0]
    earlier = clip.frames.iloc[:2].assign(t_s=[0.0, 0.1], yaw=999.0)
    clip.frames = pd.concat([earlier, clip.frames], ignore_index=True)
    table = build_windows([clip], "N2_direction", 1.0, config)
    assert table.iloc[0]["start_s"] == 0.0
    assert table.iloc[0]["yaw__mean"] == 0.0
    assert table.iloc[0]["legacy_label"] == "CAMERA_REGION"
    head = feature_names("N2_direction", config, full=False)
    assert {"yaw__mean", "face_ok__mean"} <= set(head)
    assert not {"iris_x__mean", "speaker", "natural", "start_s", "label"} & set(head)


def test_window_to_clip_predictions_are_aligned_to_gold_time(config):
    clip = examples(config)[0]
    layer = "N2_direction"
    table = build_windows([clip], layer, 1.0, config).assign(prediction="CAMERA_REGION")
    truth, predicted = clip_intervals(table, clip, layer, config)
    assert truth == [(0.0, 4.0, "CAMERA_REGION"), (4.0, 8.0, "NOTES"), (8.0, 12.0, "OTHER"),
                     (12.0, 16.0, "UNOBSERVABLE")]
    assert predicted == [(0.0, 16.0, "CAMERA_REGION")]


def test_paired_intervals_reject_different_test_windows(config):
    table = pd.DataFrame({"speaker": ["A"], "clip": ["invented"], "start_s": [0.0], "end_s": [1.0],
                          "label": ["NOTES"], "prediction": ["NOTES"]})
    with pytest.raises(ValueError, match="same held-out windows"):
        paired_interval(table, table.assign(start_s=0.5), LAYERS["N2_direction"], config)


def test_gold_requires_locked_manual(config, tmp_path):
    with pytest.raises(ValueError, match="Freeze the final annotation manual"):
        load_gold(tmp_path / "no-manifest.csv", [], tmp_path, config)


def test_gold_reader_uses_consensus_and_matching_extractor_files(config, tmp_path):
    clip = examples(config)[0]
    source, blind_id = "INVENTED_S01_T01", "ZZ00-01"
    manual = "ANNOTATION_MANUAL_N1_N2_V1.1"
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("blind_id,source_clip_id,participant_id,is_team_member,source_offset_s,source_end_s,masked_media_duration_s\n"
                        f"{blind_id},{source},synthetic,false,2.5,18.5,16\n", encoding="utf-8")
    clip.frames.to_parquet(tmp_path / f"{source}.parquet", index=False)
    (tmp_path / f"{source}.meta.json").write_text('{"feature_set_sha256": "test-version"}', encoding="utf-8")
    records = []
    for layer, spans in clip.spans.items():
        for index, span in enumerate(spans):
            record = span | {"blind_id": blind_id, "tier": "GOLD_MANUAL", "layer": layer, "label_source": "manual",
                             "manual_version": manual, "created_at": "2026-01-01T00:00:00Z"}
            ids = []
            for reviewer in ("A1", "A2"):
                annotation_id = f"{layer}-{index}-{reviewer}"
                ids.append(annotation_id)
                records.append(record | {"annotation_id": annotation_id, "reviewer_id": reviewer, "record_role": "independent"})
            records.append(record | {"annotation_id": f"{layer}-{index}-A3", "reviewer_id": "A1", "record_role": "consensus",
                                     "consensus_basis": "agreed", "source_annotation_ids": ids})
    labels = tmp_path / "labels.jsonl"
    labels.write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
    locked = config | {"manual_version": manual, "primary_speakers": 1, "gold_scenarios": ["S01"]}
    loaded, feature_hash = load_gold(manifest, [labels], tmp_path, locked)
    assert feature_hash == "test-version" and loaded[0].offset == 2.5 and loaded[0].natural
    assert all(span["record_role"] == "consensus" for spans in loaded[0].spans.values() for span in spans)
    with pytest.raises(ValueError, match="exactly one clip per speaker and scenario"):
        load_gold(manifest, [labels], tmp_path, locked | {"gold_scenarios": ["S01", "S06"]})
    labels.write_text("\n".join(json.dumps(rec) for rec in records if rec["record_role"] == "independent"), encoding="utf-8")
    with pytest.raises(ValueError, match="Incomplete consensus coverage"):
        load_gold(manifest, [labels], tmp_path, locked)


def test_synthetic_cli_compares_both_layers_and_never_passes_deployment(tmp_path):
    pytest.importorskip("lightgbm")
    destination = tmp_path / "smoke"
    assert main(["--smoke", "--out", str(destination)]) == 0
    report = json.loads((destination / "report.json").read_text())
    assert report["dataset"] == "synthetic"
    folds = json.loads((destination / "folds.json").read_text())
    assert len(folds) == 6 * (len(VARIANTS["N1_function"]) + len(VARIANTS["N2_direction"]))
    assert all(row["speaker"] not in row["training_speakers"] for row in folds)
    assert all(row["model_sha256"] and row["model_bytes"] > 0 for row in folds if row["model"] not in BASELINES)
    assert all(row["predict_s"] >= 0 and row["test_windows"] > 0 for row in folds)
    for layer in report["layers"].values():
        assert layer["status"] == "evaluated"
        for model in layer["models"].values():
            assert {"all", "natural", "scripted"} <= set(model)
            if "gate" in model:
                assert model["gate"]["status"] == "synthetic_only"
    predictions = pd.read_csv(destination / "predictions.csv")
    assert np.isfinite(predictions["confidence"]).all()
    assert predictions["speaker"].nunique() == 6
    n2 = report["layers"]["N2_direction"]["models"]
    for subset in ("all", "natural", "scripted"):
        for kind in ("logistic", "random_forest", "lightgbm"):
            head, eyes = (n2[name][subset]["window"] for name in (f"{kind}_head", f"{kind}_head_eye"))
            assert eyes["delta_vs_head_only"] == pytest.approx(eyes["macro_f1"] - head["macro_f1"])
            lo, hi = eyes["delta_vs_head_only_ci95"]
            assert -1 <= lo <= hi <= 1
    comparison = json.loads((destination / "comparison.json").read_text())
    for layer, item in comparison.items():
        assert set(item["reasons"]) == set(VARIANTS[layer])
        assert item["chosen"] is None or item["reasons"][item["chosen"]]["verdict"] == "chosen"
        assert {"predict_ms_per_1000_windows", "model_kb_median"} <= set(item["costs"]["heuristic"])
    text = (destination / "comparison.md").read_text(encoding="utf-8")
    assert "SYNTHETIC DATA" in text and "Natural macro-F1" in text and "Confusion matrices" in text


def test_model_families_and_feature_variants():
    assert family("random_forest_head_eye") == "random_forest" and family("heuristic") == "heuristic"
    assert not uses_all_features("logistic_head") and uses_all_features("logistic_head_eye")
    assert not uses_all_features("lightgbm_position") and uses_all_features("svm")


def test_speaker_map_merges_new_ids_with_sc02_ids(config, tmp_path):
    table = tmp_path / "map.csv"
    table.write_text("source_id,speaker_key\nspeaker-1,speaker-0\n", encoding="utf-8")
    mapping = load_speaker_map(table)
    merged = merge_speakers(examples(config), mapping)
    assert {clip.speaker for clip in merged} == {"speaker-0"}
    table.write_text("source_id,speaker_key\nN07,P05\nP05,P06\n", encoding="utf-8")
    with pytest.raises(ValueError, match="final keys"):
        load_speaker_map(table)
    table.write_text("source_id,speaker_key\nN07,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="needs source_id"):
        load_speaker_map(table)


def _rows(model: str, correct: list[bool]) -> pd.DataFrame:
    labels = ["NOTES", "OTHER"] * (len(correct) // 2)
    return pd.DataFrame({"model": model, "speaker": [f"S{i % 5}" for i in range(len(correct))],
                         "clip": [f"c{i % 5}" for i in range(len(correct))], "start_s": np.arange(len(correct), dtype=float),
                         "end_s": np.arange(len(correct)) + 1.0, "label": labels, "natural": True, "state": "eligible",
                         "prediction": [lab if ok else ("OTHER" if lab == "NOTES" else "NOTES") for lab, ok in zip(labels, correct)]})


def test_selection_prefers_the_simplest_tied_model_and_explains_the_rest(config):
    config = config | {"bootstrap_replicates": 200}
    n = 40
    rows = pd.concat([_rows("heuristic", [i % 2 == 0 for i in range(n)]), _rows("lightgbm_head_eye", [True] * n),
                      _rows("logistic_head", [True] * n), _rows("random_forest_head", [i % 2 == 0 for i in range(n)])])
    window = {"macro_f1": 1.0, "delta_vs_heuristic_ci95": [0.2, 0.6], "classes": {}}
    weak = {"macro_f1": 0.5, "delta_vs_heuristic_ci95": [-0.1, 0.1], "classes": {}}
    metrics = {"heuristic": {"natural": {"window": weak}, "all": {"window": weak}},
               "lightgbm_head_eye": {"natural": {"window": window}, "all": {"window": window}},
               "logistic_head": {"natural": {"window": window}, "all": {"window": window}},
               "random_forest_head": {"natural": {"window": weak}, "all": {"window": weak}}}
    decision = decide(metrics, rows, "N2_direction", config, {})
    assert decision["chosen"] == "logistic_head"
    assert decision["reasons"]["random_forest_head"]["verdict"] == "not chosen"
    assert "does not beat the rule" in decision["reasons"]["random_forest_head"]["reason"]
    assert decision["reasons"]["heuristic"]["verdict"] == "baseline"
