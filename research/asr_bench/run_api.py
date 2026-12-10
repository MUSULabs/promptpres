"""Transcribe set B (G09 team clips only) with a paid speech-to-text API (D-079).

    python -m research.asr_bench.run_api --out <run folder> --only A1 [--dry-run]

Guard, checked before any audio is sent (D-062: only G09 team clips may leave this computer):
  1. the clip is a row of the set B manifest with cloud_ok = true;
  2. the wav is not inside Data/ of the vault (participants' audio lives there);
  3. the running cost (audio hours x candidate price_usd_per_hour) stays within set_b.api_budget_usd.
Writes <run>/<candidate>/b/<clip_id>.json in the same shape as run_local ({words, audio_s, transcribe_s}).
Keys come from the environment: ELEVENLABS_API_KEY for A1. A2 (Google Chirp 3) needs a Google Cloud project
first; its adapter is added then.
"""
from __future__ import annotations

import argparse
import json
import os
import time
import wave
from pathlib import Path

from research.private_output import VAULT

from .common import candidate, load_bench, run_folder, set_b_manifest
from .sets import Clip, read_set_b


class NotAllowed(ValueError):
    pass


def audio_seconds(wav: Path) -> float:
    with wave.open(str(wav), "rb") as w:
        return w.getnframes() / w.getframerate()


def check_clips(clips: list[Clip], price_usd_per_hour: float, budget_usd: float,
                seconds=audio_seconds) -> float:
    """Raise NotAllowed unless every clip may be sent and the total fits the budget; returns the cost in USD."""
    data_dir = (VAULT / "Data").resolve()
    total = 0.0
    for clip in clips:
        if not clip.cloud_ok:
            raise NotAllowed(f"{clip.clip_id}: cloud_ok is not true in the set B manifest")
        if clip.wav.resolve().is_relative_to(data_dir):
            raise NotAllowed(f"{clip.clip_id}: audio under the vault Data/ folder never goes to an API")
        total += seconds(clip.wav) / 3600 * price_usd_per_hour
    if total > budget_usd:
        raise NotAllowed(f"estimated {total:.2f} USD is over the set B budget of {budget_usd:.2f} USD")
    return total


def elevenlabs(wav: Path, c: dict) -> list[dict]:
    """ElevenLabs speech-to-text: words with start/end seconds (spacing and audio-event items are skipped)."""
    import httpx

    with wav.open("rb") as audio:
        reply = httpx.post("https://api.elevenlabs.io/v1/speech-to-text",
                           headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
                           data={"model_id": c["model"], "language_code": "th", "tag_audio_events": "true",
                                 "timestamps_granularity": "word"},
                           files={"file": (wav.name, audio, "audio/wav")}, timeout=600)
    reply.raise_for_status()
    return [{"word": w["text"].strip(), "start_s": round(w["start"], 3), "end_s": round(w["end"], 3)}
            for w in reply.json().get("words", []) if w.get("type") == "word" and w["text"].strip()]


ADAPTERS = {"elevenlabs": elevenlabs}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", required=True, help="one API candidate id, e.g. A1")
    ap.add_argument("--dry-run", action="store_true", help="run the guard and print the cost, send nothing")
    args = ap.parse_args(argv)
    bench = load_bench()
    c = candidate(bench, args.only)
    if c["kind"] != "api" or c["api"] not in ADAPTERS:
        raise SystemExit(f"{args.only}: no API adapter yet (kind {c['kind']}, api {c.get('api')})")
    clips = read_set_b(set_b_manifest(bench))
    cost = check_clips(clips, c["price_usd_per_hour"], bench["set_b"]["api_budget_usd"])
    print(f"{len(clips)} team clips, estimated {cost:.2f} USD")
    if args.dry_run:
        return
    out = run_folder(args.out, bench) / c["id"] / "b"
    out.mkdir(parents=True, exist_ok=True)
    for clip in clips:
        target = out / f"{clip.clip_id}.json"
        if target.exists():
            continue
        start = time.perf_counter()
        words = ADAPTERS[c["api"]](clip.wav, c)
        target.write_text(json.dumps({"words": words, "audio_s": round(audio_seconds(clip.wav), 2),
                                      "transcribe_s": round(time.perf_counter() - start, 2)},
                                     ensure_ascii=False), encoding="utf-8")
        print(f"{c['id']} {clip.clip_id} {len(words)} words", flush=True)
    (out / "run.json").write_text(json.dumps({"candidate": c["id"], "model": c["model"], "api": c["api"],
                                              "estimated_cost_usd": round(cost, 3),
                                              "date": time.strftime("%Y-%m-%d")}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
