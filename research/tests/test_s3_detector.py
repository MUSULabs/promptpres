"""S3 filled-pause detector experiment: invented audio and events only."""
import json
import wave

import numpy as np
import pandas as pd
import pytest
import yaml

import research.s3.__main__ as cli
from research.s3.audio import candidate_windows, frame_features
from research.s3.data import load_clips, read_events
from research.s3.experiment import events_from_windows, score_clip
from research.s3.synthetic import RATE, VOWELS, _voiced

CONFIG = yaml.safe_load(cli.CONFIG.read_text(encoding="utf-8"))
TOKENS = ["เอ่อ", "อ่า", "อืม", "เอิ่ม", "uh", "um"]


def test_pitch_and_steadiness_follow_the_sound():
    rng = np.random.default_rng(0)
    steady = _voiced(1.0, 150, 150, VOWELS["schwa"], 1.0, rng)
    frames = frame_features(steady, RATE, CONFIG)
    middle = frames.iloc[20:-20]
    assert np.nanmedian(middle["pitch_hz"]) == pytest.approx(150, rel=0.05)
    windows = candidate_windows(np.r_[np.zeros(RATE), steady], RATE, CONFIG)
    assert windows["start_s"].min() >= 0.8          # the silent first second is never a candidate
    assert windows["steady_run__s"].max() > 0.5


def test_windows_join_into_events_and_short_ones_drop():
    windows = pd.DataFrame({"start_s": [0.0, 0.1, 0.2, 2.0, 5.0], "end_s": [0.3, 0.4, 0.5, 2.3, 5.1]})
    events = events_from_windows(windows, np.array([True, True, True, True, True]), CONFIG | {"min_event_s": 0.2})
    assert events == [(0.0, 0.5), (2.0, 2.3)]


def test_events_match_one_to_one_within_tolerance():
    row = score_clip([(1.0, 1.4), (1.3, 1.6), (9.0, 9.5)], [(1.2, 1.6), (5.0, 5.3)], CONFIG)
    assert (row["tp"], row["fp"], row["fn"]) == (1, 2, 1)
    assert score_clip([(1.6, 2.0)], [(1.0, 1.5)], CONFIG)["tp"] == 0     # 0.6 s apart: outside +/- 0.5 s


def test_human_events_keep_filled_pauses_and_count_lexical_tics(tmp_path):
    path = tmp_path / "gt.csv"
    path.write_text("clip_id,criterion,start_s,end_s,label\n"
                    "A,S3,4.6,5.1,เอ่ออ\nA,S3,12.3,12.9,แบบว่า\nA,S2,1,2,pause\nB,S3,,,ฟังทั้งคลิปแล้วไม่มี\n", encoding="utf-8")
    events, lexical = read_events(path, TOKENS)
    assert events == {"A": [(4.6, 5.1)], "B": []}
    assert lexical == {"A": 1}


def _clip_files(tmp_path, take="natural", team="false"):
    with wave.open(str(tmp_path / "a.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(np.zeros(RATE, dtype="<i2").tobytes())
    (tmp_path / "t.json").write_text(json.dumps({"words": []}), encoding="utf-8")
    manifest = tmp_path / "clips.csv"
    manifest.write_text(f"clip_id,speaker_id,take,wav,transcript,vad,is_team_member\nA,N07,{take},a.wav,t.json,,{team}\n",
                        encoding="utf-8")
    return manifest


def test_loader_maps_speakers_and_refuses_unchecked_or_team_clips(tmp_path):
    manifest = _clip_files(tmp_path)
    events = tmp_path / "gt.csv"
    events.write_text("clip_id,criterion,start_s,end_s,label\nA,S3,,,none\n", encoding="utf-8")
    clips, _ = load_clips(manifest, events, TOKENS, {"N07": "P05"})
    assert clips[0].speaker == "P05" and clips[0].natural and clips[0].events == [] and clips[0].segments is None
    events.write_text("clip_id,criterion,start_s,end_s,label\nB,S3,,,none\n", encoding="utf-8")
    with pytest.raises(ValueError, match="No human S3 check"):
        load_clips(manifest, events, TOKENS, {})
    events.write_text("clip_id,criterion,start_s,end_s,label\nA,S3,,,none\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Team footage"):
        load_clips(_clip_files(tmp_path, team="true"), events, TOKENS, {})
    with pytest.raises(ValueError, match="natural or scripted"):
        load_clips(_clip_files(tmp_path, take="induced"), events, TOKENS, {})


def test_smoke_cli_compares_detectors_with_speakers_held_out(tmp_path, monkeypatch):
    pytest.importorskip("lightgbm")
    monkeypatch.setattr(cli, "SMOKE", cli.SMOKE | {"synthetic_speakers": 3, "synthetic_seconds": 15.0,
                                                   "bootstrap_replicates": 50})
    out = tmp_path / "s3"
    assert cli.main(["--smoke", "--out", str(out)]) == 0
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["dataset"] == "synthetic"
    assert set(report["results"]) == {"transcript_rule", "transcript_acoustic_rule", "logistic", "random_forest", "lightgbm"}
    for model in report["results"].values():
        assert {"all", "natural", "scripted"} <= set(model)
        assert {"precision", "recall", "f1", "false_alarms_per_clip", "count_mae_per_clip"} <= set(model["all"])
    folds = json.loads((out / "folds.json").read_text(encoding="utf-8"))
    assert len(folds) == 3 * 3
    assert all(row["speaker"] not in row["training_speakers"] and row["model_bytes"] > 0 for row in folds)
    decision = report["decision"]
    assert decision["chosen"] is None or decision["reasons"][decision["chosen"]]["verdict"] == "chosen"
    assert set(decision["reasons"]) == set(report["results"])
    text = (out / "comparison.md").read_text(encoding="utf-8")
    assert "SYNTHETIC AUDIO" in text and "False alarms / clip" in text
