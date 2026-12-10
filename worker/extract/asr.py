"""ASR: VISAI OpenSpeech Flash (CTC head) -> transcript.json (timed pieces with start/end seconds).

Chosen by the D-079 benchmark (10 Dec 2026, 45 read-aloud takes of 15 speakers) and approved as D-090: it kept
93/120 scripted fillers against 61/120 for faster-whisper large-v3 + initial prompt, at about the same CER
(14.6% vs 15.6%) and RTF 0.06 on the GTX 1650. Model: VISAI-AI/visai-openspeech-offline-flash-preview [86]
(CC BY-SA 4.0), run with VISAI's own ONNX engine (github.com/visai-ai/visai-openspeech-inference-server,
Apache-2.0) inside this process: the audio never leaves the computer.

Flash mode = encoder + CTC head, greedy: no decoder, so no repetition loops. No initial prompt (the model has none)
and no word boost (the fillers are single tokens, which boost does not change: same text on every bench file).

Word times: the CTC head gives one time per token (80 ms frames), not per word. Every token becomes one "piece" in
`words`, the same shape as Whisper's pieces; the S3 counter (worker.extract.fillers) glues pieces into text and cuts
words with PyThaiNLP, so the bench scored exactly this representation. A Thai character is often split into several
byte tokens (<0xE0><0xB8><0x81>): those are joined back into one piece whose time runs from the first byte token to
the last. Pieces with no time borrow the time of the piece before (or after) them; transcript.json counts them.
On the bench, piece starts lag voice onset by a median 0.08 s (78% within 0.2 s; large-v3: 96%).

Device: tries config `asr.devices` in order (cuda fp32 -> cpu fp32). The engine refuses a silent fallback from CUDA
to CPU, and after one CUDA failure later sessions in the same process (worker.runner) go straight to CPU.
"""
from __future__ import annotations

import gc
import json
import re
import time
from pathlib import Path

import numpy as np

from worker.prep import load_wav
from worker.settings import MODELS_DIR

BYTE = re.compile(r"^<0x([0-9A-Fa-f]{2})>$")
SPECIAL = re.compile(r"^<\|[^|]*\|>$")       # control tokens such as <|eot|>: not speech, dropped

# set once a CUDA load/decode fails; later sessions in the same process go straight to CPU
_cuda_failed: str | None = None


def model_dir(cfg: dict) -> Path:
    """Folder of the model package (tools/download_models.py puts it there)."""
    return MODELS_DIR / cfg["model_dir"]


def engine_class():
    """VISAI's Engine (imported late: the API process and the tests never need onnxruntime-gpu)."""
    from speech_server.runtime import Engine
    return Engine


def ort_version() -> str:
    import onnxruntime
    return onnxruntime.__version__


def gpu_used_mb() -> int | None:
    """GPU memory in use right now (nvidia-smi), to check the 4 GB budget. None if unavailable."""
    import subprocess
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(out.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def cuda_problem() -> str | None:
    """Why CUDA can't be used, or None. Checked before loading, so a machine without a GPU never tries it."""
    import onnxruntime
    if "CUDAExecutionProvider" not in onnxruntime.get_available_providers():
        return "onnxruntime has no CUDA provider (needs onnxruntime-gpu)"
    if gpu_used_mb() is None:
        return "no NVIDIA GPU (nvidia-smi)"
    return None


def load_model(cfg: dict):
    """First (device, precision) whose engine loads AND decodes 1 s of silence; returns (engine, device, precision,
    errors seen)."""
    global _cuda_failed
    errors = []
    no_cuda = _cuda_failed or cuda_problem()
    Engine = engine_class()
    for device, precision in cfg["devices"]:
        if device == "cuda" and no_cuda:
            errors.append(f"cuda/{precision}: skipped ({no_cuda})")
            continue
        try:
            extra = {"threads": cfg["cpu_threads"]} if device == "cpu" else {"gpu_mem_limit_mb": cfg["gpu_mem_limit_mb"]}
            engine = Engine(str(model_dir(cfg)), device=device, precision=precision, mode=cfg["mode"],
                            lang=cfg["language"], batch_size=cfg["batch_size"], max_seconds=cfg["max_seconds"],
                            min_seconds=cfg["min_seconds"], cut=cfg["cut"], timestamps="token",
                            word_boost=False, align=False, **extra)
            engine.transcribe([np.zeros(16000, dtype=np.float32)])
            return engine, device, precision, errors
        except Exception as e:  # noqa: BLE001 — fall through to the next device
            errors.append(f"{device}/{precision}: {type(e).__name__}: {str(e)[:160]}")
            if device == "cuda":
                no_cuda = _cuda_failed = "an earlier CUDA attempt failed"   # never retry CUDA in this process
    raise RuntimeError("โหลดโมเดลถอดเสียงไม่ได้: " + " | ".join(errors))


def join_bytes(tokens: list[dict]) -> list[tuple[str, list[dict]]]:
    """(text, tokens) per piece. SentencePiece marks a word start with "▁" (made a space here; the S3 counter and CER
    do not use spaces). Byte tokens are collected until they decode as UTF-8, then become one piece."""
    raw, pending, span = [], b"", []
    for tok in tokens:
        if SPECIAL.match(tok.get("text") or ""):
            continue
        m = BYTE.match(tok.get("text") or "")
        if m:
            pending += bytes([int(m.group(1), 16)])
            span.append(tok)
            try:
                text = pending.decode("utf-8")
            except UnicodeDecodeError:
                continue                          # a Thai character needs 3 bytes: wait for the rest
            raw.append((text, span))
            pending, span = b"", []
            continue
        if pending:                               # broken byte run: keep what decodes, never invent characters
            raw.append((pending.decode("utf-8", errors="ignore"), span))
            pending, span = b"", []
        raw.append(((tok.get("text") or "").replace("▁", " "), [tok]))
    if pending:
        raw.append((pending.decode("utf-8", errors="ignore"), span))
    return raw


def token_pieces(tokens: list[dict]) -> tuple[list[dict], int]:
    """Engine tokens [{text, start, end}] -> pieces [{word, start_s, end_s, probability}] and how many got a borrowed
    time. The CTC head gives no probability per token: `probability` is null (nothing reads it)."""
    pieces, borrowed = [], 0
    for text, group in join_bytes(tokens):
        if not text.strip():
            continue
        starts = [t["start"] for t in group if t.get("start") is not None]
        ends = [t["end"] for t in group if t.get("end") is not None]
        pieces.append({"word": text.strip(), "start_s": min(starts) if starts else None,
                       "end_s": max(ends) if ends else None, "probability": None})
    # Fill missing times from the piece before, or from the piece after at the very start.
    for i, p in enumerate(pieces):
        if p["start_s"] is None or p["end_s"] is None:
            borrowed += 1
            before = next((q for q in reversed(pieces[:i]) if q["end_s"] is not None), None)
            after = next((q for q in pieces[i + 1:] if q["start_s"] is not None), None)
            t = before["end_s"] if before else (after["start_s"] if after else 0.0)
            p["start_s"] = p["start_s"] if p["start_s"] is not None else t
            p["end_s"] = p["end_s"] if p["end_s"] is not None else p["start_s"]
    for p in pieces:
        p["start_s"], p["end_s"] = round(p["start_s"], 3), round(max(p["end_s"], p["start_s"]), 3)
    return pieces, borrowed


def model_name(cfg: dict) -> str:
    """The package's own name from spec.json (e.g. flash-offline-1811-p10)."""
    return json.loads((model_dir(cfg) / "spec.json").read_text(encoding="utf-8"))["name"]


def version_string(t: dict) -> str:
    """What goes into result.versions.asr (CLAUDE.md rule 8)."""
    return (f"visai-openspeech {t['model']} @{str(t.get('revision') or '?')[:7]} {t['params']['mode']} "
            f"{t['device']}/{t['compute_type']} ort{t.get('onnxruntime', '?')}")


def transcribe(audio_wav: Path, out_json: Path, cfg: dict) -> dict:
    """Write transcript.json: {model, revision, device, compute_type, text, words: [{word, start_s, end_s, probability}]}."""
    t0 = time.perf_counter()
    engine, device, precision, errors = load_model(cfg)
    load_s = time.perf_counter() - t0
    try:
        samples, rate = load_wav(audio_wav)
        if rate != 16000:
            raise ValueError(f"audio.wav ต้องเป็น 16 kHz (ได้ {rate} Hz)")
        res = engine.transcribe([samples], options={"lang": cfg["language"], "timestamps": "token"})[0]
        words, borrowed = token_pieces(res.get("token_times") or [])
        gpu_mb = gpu_used_mb() if device == "cuda" else None
    finally:
        # free the engine (and its VRAM) here, not whenever Python gets to it: the runner analyses
        # several clips in one process on a 4 GB GPU
        del engine
        gc.collect()
    out = {"model": model_name(cfg), "engine": "visai-openspeech", "hf_repo": cfg["hf_repo"],
           "revision": cfg["revision"], "onnxruntime": ort_version(), "device": device, "compute_type": precision,
           "device_errors": errors, "gpu_used_mb_after": gpu_mb,
           "params": {k: cfg[k] for k in ("mode", "language", "max_seconds", "min_seconds", "cut", "batch_size")},
           "word_times": "CTC token times (80 ms frames)", "pieces_borrowed_time": borrowed,
           "load_s": round(load_s, 1), "transcribe_s": round(time.perf_counter() - t0 - load_s, 1),
           "text": res.get("text", ""), "words": [w for w in words if w["word"]]}
    Path(out_json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out
