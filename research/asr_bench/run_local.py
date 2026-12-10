"""Transcribe a benchmark set with local models, decoded exactly like the pipeline (D-079).

    python -m research.asr_bench.run_local --out <run folder> --set a --only L1,L3 [--limit 2]

The model is loaded with worker.extract.asr.load_model (same device order and checks as the pipeline) and decoded
with the same BatchedInferencePipeline call as worker.extract.asr.transcribe; only `model` differs per candidate.
Writes <run>/<candidate>/<set>/<clip_id>.json ({words, audio_s, transcribe_s}) and <run>/<candidate>/<set>/run.json
(device, compute type, load time, peak GPU memory). Clips already written are skipped, so a stopped run resumes.
"""
from __future__ import annotations

import argparse
import gc
import json
import threading
import time
from pathlib import Path

from faster_whisper import BatchedInferencePipeline

from worker.extract.asr import gpu_used_mb, load_model
from worker.prep import load_wav

from .common import (
    CODE,
    candidate,
    condition_folder,
    condition_settings,
    load_bench,
    run_folder,
    set_a_root,
    set_b_manifest,
)
from .sets import read_set_a, read_set_b


class PeakGpu:
    """Samples nvidia-smi every half second while a model runs; .peak = highest MB seen."""

    def __init__(self):
        self.peak, self._stop = None, threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _loop(self):
        while not self._stop.is_set():
            used = gpu_used_mb()
            if used is not None:
                self.peak = max(self.peak or 0, used)
            self._stop.wait(0.5)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()


def model_ref(c: dict) -> str:
    """faster-whisper alias (large-v3, large-v3-turbo) or a converted folder under the code checkout."""
    return str(CODE / c["model"]) if c["model"].startswith("models/") else c["model"]


def transcribe(pipe, samples, cfg: dict) -> list[dict]:
    """Same call and word handling as worker.extract.asr.transcribe."""
    segments, _ = pipe.transcribe(
        samples, language=cfg["language"], word_timestamps=True, beam_size=cfg["beam_size"],
        chunk_length=cfg["chunk_length"], batch_size=cfg["batch_size"],
        initial_prompt=cfg["initial_prompt"] or None,
        vad_filter=True, vad_parameters={"min_silence_duration_ms": cfg["vad_min_silence_ms"],
                                         "speech_pad_ms": cfg["vad_speech_pad_ms"]})
    words = []
    for seg in segments:
        for w in seg.words or []:
            if w.word.strip():
                words.append({"word": w.word.strip(), "start_s": round(w.start, 3), "end_s": round(w.end, 3),
                              "probability": round(w.probability, 4)})
    return words


def run_candidate(c: dict, items: list[tuple[str, Path]], out: Path, cfg: dict) -> dict:
    todo = [(clip, wav) for clip, wav in items if not (out / f"{clip}.json").exists()]
    out.mkdir(parents=True, exist_ok=True)
    if not todo:
        # Nothing left to transcribe. A run stopped after its last clip has no run.json: say so instead of failing.
        if (out / "run.json").exists():
            return json.loads((out / "run.json").read_text(encoding="utf-8"))
        return {"candidate": c["id"], "note": "every clip was already transcribed; run.json was not written"}
    cfg = dict(cfg, model=model_ref(c))
    with PeakGpu() as gpu:
        t0 = time.perf_counter()
        model, device, compute, errors = load_model(cfg)
        load_s = time.perf_counter() - t0
        pipe = BatchedInferencePipeline(model=model)
        try:
            for n, (clip, wav) in enumerate(todo, start=1):
                samples, rate = load_wav(wav)
                start = time.perf_counter()
                words = transcribe(pipe, samples, cfg)
                record = {"words": words, "audio_s": round(len(samples) / rate, 2),
                          "transcribe_s": round(time.perf_counter() - start, 2)}
                (out / f"{clip}.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
                print(f"{c['id']} {n}/{len(todo)} {clip} {record['transcribe_s']} s", flush=True)
        finally:
            del pipe, model
            gc.collect()
    previous = json.loads((out / "run.json").read_text(encoding="utf-8")) if (out / "run.json").exists() else {}
    peaks = [p for p in (previous.get("peak_gpu_mb"), gpu.peak) if p is not None]
    info = {"candidate": c["id"], "model": cfg["model"], "device": device, "compute_type": compute,
            "device_errors": errors, "load_s": round(load_s, 1), "peak_gpu_mb": max(peaks) if peaks else None,
            "settings": {k: cfg[k] for k in ("language", "chunk_length", "batch_size", "beam_size",
                                             "vad_min_silence_ms", "vad_speech_pad_ms", "initial_prompt")}}
    if previous and previous.get("device") != device:
        info["note"] = f"earlier part ran on {previous.get('device')}/{previous.get('compute_type')}"
    (out / "run.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--set", choices=["a", "b"], default="a")
    ap.add_argument("--only", required=True, help="comma-separated local candidate ids, e.g. L1,L2")
    ap.add_argument("--limit", type=int, help="first N clips only (smoke test)")
    ap.add_argument("--condition", default="prompt", help="decoding condition from candidates.yaml: prompt | noprompt")
    args = ap.parse_args(argv)
    bench = load_bench()
    if args.condition not in bench["conditions"]:
        raise SystemExit(f"--condition must be one of {', '.join(bench['conditions'])}")
    out = run_folder(args.out, bench)
    if args.set == "a":
        items = [(t.clip_id, t.wav) for t in read_set_a(set_a_root(bench), bench["set_a"]["takes"])]
    else:
        items = [(c.clip_id, c.wav) for c in read_set_b(set_b_manifest(bench))]
    items = items[: args.limit] if args.limit else items
    cfg = condition_settings(bench, args.condition)
    for cid in args.only.split(","):
        c = candidate(bench, cid.strip())
        if c["kind"] != "local":
            raise SystemExit(f"{cid} is not a local faster-whisper candidate (kind {c['kind']})")
        info = run_candidate(c, items, condition_folder(out, c["id"], args.set, bench, args.condition), cfg)
        print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
