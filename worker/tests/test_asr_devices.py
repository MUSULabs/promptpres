"""asr: device order with a fake VISAI Engine, and CTC tokens -> timed pieces (no model files, no GPU needed)."""
import pytest

from worker.extract import asr
from worker.settings import pipeline_config

CFG = pipeline_config()["asr"]


class FakeEngine:
    calls: list = []
    fail_on: set = set()

    def __init__(self, model_dir, device, precision, **kw):
        FakeEngine.calls.append((device, precision, kw.get("threads")))
        self.device, self.kw = device, kw

    def transcribe(self, arrays, options=None):
        if self.device in FakeEngine.fail_on:
            raise RuntimeError("encoder5_ctc.fp32: asked for CUDAExecutionProvider, ORT gave ['CPUExecutionProvider']")
        return [{"text": "", "token_times": []}]


@pytest.fixture
def fake(monkeypatch):
    FakeEngine.calls, FakeEngine.fail_on = [], set()
    monkeypatch.setattr(asr, "engine_class", lambda: FakeEngine)
    monkeypatch.setattr(asr, "_cuda_failed", None)
    return FakeEngine


def test_config_is_flash_mode_without_prompt_or_boost():
    assert CFG["mode"] == "ctc" and CFG["language"] == "th"
    assert CFG["devices"][0] == ["cuda", "fp32"] and CFG["devices"][-1] == ["cpu", "fp32"]
    assert "initial_prompt" not in CFG and "word_boost" not in CFG
    assert len(CFG["revision"]) == 40                               # a pinned commit, not a branch name


def test_cuda_first_when_available(fake, monkeypatch):
    monkeypatch.setattr(asr, "cuda_problem", lambda: None)
    _, device, precision, errors = asr.load_model(CFG)
    assert (device, precision, errors) == ("cuda", "fp32", [])
    assert fake.calls == [("cuda", "fp32", None)]                   # threads only for CPU


def test_engine_gets_ctc_token_times_and_no_boost(fake, monkeypatch):
    monkeypatch.setattr(asr, "cuda_problem", lambda: None)
    engine, *_ = asr.load_model(CFG)
    assert engine.kw["mode"] == "ctc" and engine.kw["timestamps"] == "token"
    assert engine.kw["word_boost"] is False and engine.kw["align"] is False   # -> CTC-only encoder graph


def test_no_cuda_goes_straight_to_cpu(fake, monkeypatch):
    monkeypatch.setattr(asr, "cuda_problem", lambda: "onnxruntime has no CUDA provider")
    _, device, _, errors = asr.load_model(CFG)
    assert device == "cpu"
    assert fake.calls == [("cpu", "fp32", CFG["cpu_threads"])]
    assert len(errors) == 1 and "skipped" in errors[0]


def test_cuda_failure_is_remembered_for_the_next_session(fake, monkeypatch):
    """worker.runner keeps one process: after CUDA failed once, the next clip must not try CUDA again."""
    monkeypatch.setattr(asr, "cuda_problem", lambda: None)
    fake.fail_on = {"cuda"}
    _, device, _, errors = asr.load_model(CFG)
    assert device == "cpu" and "RuntimeError" in errors[0]
    fake.calls.clear()
    _, device, _, errors = asr.load_model(CFG)
    assert device == "cpu" and [c[0] for c in fake.calls] == ["cpu"]
    assert "earlier CUDA attempt failed" in errors[0]


def tok(text, start, end):
    return {"text": text, "start": start, "end": end}


def test_byte_tokens_join_into_one_thai_character_with_their_time_span():
    # "ก" = E0 B8 81 in UTF-8, split over three CTC tokens
    pieces, borrowed = asr.token_pieces([tok("<0xE0>", 1.0, 1.08), tok("<0xB8>", 1.08, 1.16), tok("<0x81>", 1.16, 1.24)])
    assert pieces == [{"word": "ก", "start_s": 1.0, "end_s": 1.24, "probability": None}] and borrowed == 0


def test_word_start_marker_and_control_tokens():
    pieces, _ = asr.token_pieces([tok("<|eot|>", 0.0, 0.08), tok("▁เอ่อ", 0.4, 0.48), tok("▁", 0.5, 0.58),
                                  tok("ครับ", 0.6, 0.68)])
    assert [p["word"] for p in pieces] == ["เอ่อ", "ครับ"]            # <|eot|> and the bare marker are dropped


def test_untimed_pieces_borrow_a_neighbour_time():
    pieces, borrowed = asr.token_pieces([tok("ก่อน", None, None), tok("กลาง", 2.0, 2.08), tok("หลัง", None, None)])
    assert borrowed == 2
    assert (pieces[0]["start_s"], pieces[0]["end_s"]) == (2.0, 2.0)  # first piece: the next piece's start
    assert (pieces[2]["start_s"], pieces[2]["end_s"]) == (2.08, 2.08)  # later piece: the previous piece's end


def test_broken_byte_run_never_invents_characters():
    pieces, _ = asr.token_pieces([tok("<0xE0>", 1.0, 1.08), tok("ดี", 1.1, 1.2)])
    assert [p["word"] for p in pieces] == ["ดี"]


def test_version_string_names_model_revision_and_runtime():
    t = {"model": "flash-offline-1811-p10", "revision": CFG["revision"], "params": {"mode": "ctc"},
         "device": "cuda", "compute_type": "fp32", "onnxruntime": "1.21.1"}
    assert asr.version_string(t) == f"visai-openspeech flash-offline-1811-p10 @{CFG['revision'][:7]} ctc cuda/fp32 ort1.21.1"
