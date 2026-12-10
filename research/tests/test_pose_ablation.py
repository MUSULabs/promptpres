"""D-089: the pose lite vs full comparison only pairs two runs that differ in the pose model alone."""
import json

import pandas as pd
import pytest
import yaml

from research.features.provenance import params_hash
from research.model.__main__ import CONFIG
from research.model.pose_ablation import compare, main, markdown

CFG = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) | {"bootstrap_replicates": 50}
POSE = "face.task=face_landmarker@1 hand.task=hand_landmarker@2 pose.task=pose_landmarker_{}@3"


def write_run(folder, pose, wrong_every=0, inputs=None):
    rows = []
    for s in range(4):
        for w in range(8):
            label = ("GESTURE", "REST_OR_HOLD")[w % 2]
            wrong = wrong_every and w % wrong_every == 0
            rows.append({"clip": f"c{s}", "speaker": f"s{s}", "natural": True, "speech_mode": "natural",
                         "start_s": w * 0.5, "end_s": w * 0.5 + 1, "label": label, "state": "eligible",
                         "label_source": "x", "collection": "D071", "layer": "N1_function", "model": "logistic",
                         "prediction": "REST_OR_HOLD" if wrong and label == "GESTURE" else label,
                         "confidence": 1.0, "abstained": False})
    folder.mkdir()
    pd.DataFrame(rows).to_csv(folder / "predictions.csv", index=False)
    report = {"config_sha256": params_hash(CFG),
              "inputs": {"feature_set_sha256": "same", "landmark_models": POSE.format(pose)} | (inputs or {})}
    (folder / "report.json").write_text(json.dumps(report))
    (folder / "comparison.json").write_text(json.dumps({
        "N1_function": {"status": "evaluated", "chosen": "logistic"},
        "N2_direction": {"status": "descriptive_only", "chosen": None}}))
    return folder


def test_lite_scored_on_the_same_windows(tmp_path):
    full, lite = write_run(tmp_path / "f", "full"), write_run(tmp_path / "l", "lite", wrong_every=2)
    result = compare(full, lite, CFG)
    row = result["layers"]["N1_function"]["cohorts"]["all"]
    assert (row["windows_both"], row["speakers"]) == (32, 4)
    # Macro-F1 averages all four N1 classes, as in the runner, so two perfect classes give 0.5.
    assert row["macro_f1_full"] == 0.5 and row["macro_f1_lite"] < 0.5
    assert row["full_minus_lite_ci95"][0] > 0
    assert result["layers"]["N2_direction"]["note"] == "no model chosen in the full run"
    assert "| all | 32 | 4 | 0.500 |" in markdown(result)
    (tmp_path / "cfg.yaml").write_text(yaml.safe_dump(CFG), encoding="utf-8")
    assert main(["--full", str(full), "--lite", str(lite), "--config", str(tmp_path / "cfg.yaml"),
                 "--out", str(tmp_path / "o")]) == 0
    assert (tmp_path / "o/pose_ablation.md").is_file()


@pytest.mark.parametrize(("lite_pose", "inputs", "message"), [
    ("full", None, "pose full run and a pose lite run"),
    ("lite", {"manifest_sha256": "other"}, "manifest_sha256"),
])
def test_runs_must_differ_only_in_pose(tmp_path, lite_pose, inputs, message):
    full, lite = write_run(tmp_path / "f", "full"), write_run(tmp_path / "l", lite_pose, inputs=inputs)
    with pytest.raises(ValueError, match=message):
        compare(full, lite, CFG)


def test_other_config_refused(tmp_path):
    full, lite = write_run(tmp_path / "f", "full"), write_run(tmp_path / "l", "lite")
    with pytest.raises(ValueError, match="locked config"):
        compare(full, lite, CFG | {"seed": CFG["seed"] + 1})
