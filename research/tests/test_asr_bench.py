"""D-079 ASR benchmark: the numbers and the guard, on made-up text (no audio, no model)."""
from pathlib import Path

import pytest

from research.asr_bench import common, metrics, run_api
from research.asr_bench.sets import Clip, Step, Take, spoken_script
from research.private_output import VAULT

SPEC = common.filler_spec(common.load_bench())


def words(*pieces):
    """[(text, start)] -> words 0.3 s long."""
    return [{"word": w, "start_s": t, "end_s": t + 0.3} for w, t in pieces]


def test_cer_zero_for_same_text_and_ignores_spaces_and_punctuation():
    assert metrics.cer([("พัดลมหยุดส่าย ครับ", "พัดลม หยุดส่าย, ครับ")]) == (0, len("พัดลมหยุดส่ายครับ"))


def test_cer_counts_one_missing_character():
    edits, chars = metrics.cer([("abcd", "abd")])
    assert (edits, chars) == (1, 4)


def test_edit_distance_basic_cases():
    assert metrics.edit_distance("", "abc") == 3
    assert metrics.edit_distance("kitten", "sitting") == 3


def test_stage_directions_are_not_spoken():
    assert spoken_script("พัดลมหยุดส่าย[หายใจเข้า]กล้อง") == "พัดลมหยุดส่าย กล้อง"


def test_script_fillers_counts_whole_words_only():
    assert metrics.script_fillers("อย่างแรก เอ่อ พัดลมหยุดส่าย เอ่อ กล้อง", SPEC) == 2
    assert metrics.script_fillers("อ่านหนังสือ", SPEC) == 0


def _take(step_code="FILLER", variant="er", text="อย่างแรก เอ่อ พัดลม เอ่อ กล้อง"):
    return Take("N01_T3_01", "N01", "T3", Path("x.wav"), [Step(step_code, variant, 10.0, 20.0, text)])


def test_filler_recall_full_and_dropped():
    take = _take()
    kept = words(("อย่างแรก", 10.5), ("เอ่อ", 11.5), ("พัดลม", 12.5), ("เอ่อ", 14.0), ("กล้อง", 15.0))
    dropped = words(("อย่างแรก", 10.5), ("พัดลม", 12.5), ("เอ่อ", 14.0), ("กล้อง", 15.0))
    full = metrics.score_set_a([take], {take.clip_id: kept}, SPEC, 0.5)
    half = metrics.score_set_a([take], {take.clip_id: dropped}, SPEC, 0.5)
    assert full["filler_recall"] == 1.0 and full["cer"] == 0.0
    assert half["filler_recall"] == 0.5 and half["cer"] > 0


def test_extra_filler_in_clean_step_is_a_false_filler():
    take = _take("SPEECH", "normal", "เราอยากให้พัดลมหยุดส่าย")
    hyp = words(("เรา", 10.5), ("เอ่อ", 11.5), ("อยากให้พัดลมหยุดส่าย", 12.5))
    s = metrics.score_set_a([take], {take.clip_id: hyp}, SPEC, 0.5)
    assert s["false_fillers"] == 1 and s["filler_recall"] is None


def test_choose_applies_gates_then_rank_then_tie():
    rows = [{"id": "L1", "word_timestamps": True, "peak_gpu_mb": 3500, "rtf": 0.6, "filler_recall": 0.50, "cer": 0.10},
            {"id": "L3", "word_timestamps": True, "peak_gpu_mb": 3600, "rtf": 0.7, "filler_recall": 0.80, "cer": 0.08},
            {"id": "L2", "word_timestamps": True, "peak_gpu_mb": 2500, "rtf": 0.2, "filler_recall": 0.78, "cer": 0.085},
            {"id": "L9", "word_timestamps": True, "peak_gpu_mb": 5000, "rtf": 0.5, "filler_recall": 0.99, "cer": 0.01}]
    winner, out = metrics.choose(rows, common.load_bench())
    assert winner == "L2"                       # within the tie band of L3 and faster
    assert out[3]["gate"].startswith("GPU")     # over 4 GB cannot win



def test_choose_drops_repeated_syllable_output():
    rows = [{"id": "L1", "word_timestamps": True, "peak_gpu_mb": 2600, "rtf": 0.35, "filler_recall": 0.39, "cer": 0.18},
            {"id": "L4", "word_timestamps": True, "peak_gpu_mb": 2700, "rtf": 0.70, "filler_recall": 0.90, "cer": 2.0}]
    winner, out = metrics.choose(rows, common.load_bench())
    assert winner == "L1" and out[1]["gate"].startswith("CER")


def test_noprompt_condition_only_removes_the_prompt(tmp_path):
    bench = common.load_bench()
    with_prompt = common.condition_settings(bench, "prompt")
    without = common.condition_settings(bench, "noprompt")
    assert with_prompt["initial_prompt"] and without["initial_prompt"] == ""
    assert {k: v for k, v in without.items() if k != "initial_prompt"} ==         {k: v for k, v in with_prompt.items() if k != "initial_prompt"}
    assert common.condition_folder(tmp_path, "L1", "a", bench, "noprompt") == tmp_path / "L1" / "a-noprompt"
    assert common.condition_folder(tmp_path, "L1", "a", bench, "prompt") == tmp_path / "L1" / "a"

def test_api_guard_refuses_participant_audio_and_unmarked_clips(tmp_path):
    team = tmp_path / "team.wav"
    one_minute = lambda _wav: 60.0
    run_api.check_clips([Clip("G09_01", team, "", True)], 0.4, 5.0, seconds=one_minute)
    with pytest.raises(run_api.NotAllowed, match="cloud_ok"):
        run_api.check_clips([Clip("G09_02", team, "", False)], 0.4, 5.0, seconds=one_minute)
    private = VAULT / "Data" / "Research_Private" / "D071" / "field_reading" / "N01" / "x.wav"
    with pytest.raises(run_api.NotAllowed, match="Data/"):
        run_api.check_clips([Clip("N01_T0_04", private, "", True)], 0.4, 5.0, seconds=one_minute)
    with pytest.raises(run_api.NotAllowed, match="budget"):
        run_api.check_clips([Clip("G09_03", team, "", True)], 400.0, 5.0, seconds=one_minute)


def test_run_folder_refuses_places_outside_the_private_area(tmp_path):
    with pytest.raises(ValueError):
        common.run_folder(common.CODE / "data" / "asr_bench_x", common.load_bench())


def test_listening_kit_finds_false_fillers_and_matched_controls():
    import random

    from research.asr_bench import listen
    take = Take("N01_T0_01", "N01", "T0", Path("x.wav"),
                [Step("READ_BASELINE", "normal", 10.0, 30.0, "พัดลมหยุดส่ายแล้วลมผ่านหน้าพอดี")])
    hyp = {take.clip_id: words(("พัดลม", 10.5), ("อ่า", 20.0), ("หยุดส่าย", 21.0))}
    spots = listen.find_spots([take], hyp, SPEC, 0.5)
    assert [(s["kind"], s["start_s"]) for s in spots] == [("detection", 20.0)]
    controls = listen.controls_for(spots, [take], hyp, SPEC, random.Random(1))
    assert len(controls) == 1 and controls[0]["kind"] == "control"
    assert abs(controls[0]["start_s"] - 20.0) > listen.CLEAR_S          # nowhere near the counted filler
    assert 10.0 <= controls[0]["start_s"] <= 30.0                       # same script line


def test_listening_kit_counts_a_filler_in_two_overlapping_windows_once():
    from research.asr_bench import listen
    take = Take("N01_T0_01", "N01", "T0", Path("x.wav"),
                [Step("READ_BASELINE", "normal", 10.0, 20.0, "พัดลมหยุดส่าย"),
                 Step("READ_BASELINE", "normal", 20.2, 30.0, "แล้วลมผ่านหน้าพอดี")])
    hyp = {take.clip_id: words(("พัดลม", 10.5), ("อ่า", 20.1), ("แล้วลม", 21.0))}   # inside both padded windows
    spots = listen.find_spots([take], hyp, SPEC, 0.5)
    assert [(s["kind"], s["start_s"]) for s in spots] == [("detection", 20.1)]


def test_resume_with_every_clip_done_and_no_run_json(tmp_path):
    pytest.importorskip("faster_whisper")
    from research.asr_bench import run_local
    (tmp_path / "N01_T0_01.json").write_text('{"words": [], "audio_s": 1, "transcribe_s": 1}', encoding="utf-8")
    info = run_local.run_candidate({"id": "L1", "model": "large-v3"}, [("N01_T0_01", Path("x.wav"))], tmp_path, {})
    assert info["candidate"] == "L1" and "note" in info
