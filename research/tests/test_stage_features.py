"""D-089: staging per-speaker feature folders for a pose lite run and a pose full run."""
import json

import pytest

from research.model.stage_features import stage
from research.tests.test_d071_model_input import landmark_models


def put(folder, clip, pose="_full"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{clip}.parquet").write_bytes(b"x")
    (folder / f"{clip}.meta.json").write_text(json.dumps({"models": landmark_models(pose)}))


def test_flat_folder_from_speaker_folders(tmp_path):
    put(tmp_path / "src/N01/h/features", "N01_T0_01")
    put(tmp_path / "src/N02/h/features", "N02_T0_01")
    count, key = stage(tmp_path / "src", tmp_path / "out", expect=2)
    assert count == 2 and "pose_landmarker_full" in key
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [
        "N01_T0_01.meta.json", "N01_T0_01.parquet", "N02_T0_01.meta.json", "N02_T0_01.parquet"]


@pytest.mark.parametrize(("second", "expect", "message"), [
    ("_lite", None, "Mixed landmark"), ("_full", 3, "Expected 3")])
def test_mixed_or_short_sets_refused(tmp_path, second, expect, message):
    put(tmp_path / "src/a", "N01_T0_01")
    put(tmp_path / "src/b", "N02_T0_01", second)
    with pytest.raises(ValueError, match=message):
        stage(tmp_path / "src", tmp_path / "out", expect=expect)
    assert not (tmp_path / "out").exists()


def test_manifest_keeps_only_listed_clips(tmp_path):
    put(tmp_path / "src", "G1_P01_S01_T01")
    put(tmp_path / "src", "G1_P02_S01_T01", "_lite")  # not in the manifest, so the mix does not matter
    (tmp_path / "m.csv").write_text(
        "# private\nblind_id,source_clip_id,is_team_member,source_offset_s,source_end_s,masked_media_duration_s\n"
        "X1,G1_P01_S01_T01,false,0,5,5\n")
    assert stage(tmp_path / "src", tmp_path / "out", manifest=tmp_path / "m.csv")[0] == 1
