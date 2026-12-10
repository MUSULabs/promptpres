"""Transcribe a benchmark set with the VISAI OpenSpeech server running on this computer (D-079, bench v1.2).

    1. start the server (its own Python 3.12 venv, see research/asr_bench/README in candidates.yaml L7):
       models/visai/.venv/Scripts/python -m speech_server serve --model models/visai/offline --device cuda
           --host 127.0.0.1 --port 8000 --modes decoder,ctc --decodes greedy,beam --no-auth
    2. python -m research.asr_bench.run_server --out <run folder> --set a --only L7,L8,L9 [--condition noprompt]

Each clip goes to POST /v1/transcribe on 127.0.0.1 only (the audio never leaves this computer), with the candidate's
mode/decode, lang=th and token timestamps. Writes the same files as run_local.py, so score.py and listen.py read them
unchanged: <run>/<candidate>/<set>/<clip_id>.json ({words, audio_s, transcribe_s, text, ...}) and run.json.

Word times: the server gives one time per token (CTC head, 80 ms frames), not per word. Every token becomes one
"piece" in `words`, the same shape as Whisper's pieces; the S3 counter (worker.extract.fillers) already glues pieces
into text and cuts words with PyThaiNLP, so it treats both models alike. A Thai character is often split into
several byte tokens (e.g. <0xE0><0xB8><0x81>): those are joined back into one piece whose time runs from the first
byte token to the last. Tokens the CTC head could not place have no time; they take the time of the token before
(or after) them, and run.json counts how many did. The accuracy of these times has not been measured (model card).
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .common import (
    asr_settings,
    candidate,
    condition_folder,
    load_bench,
    run_folder,
    set_a_root,
    set_b_manifest,
)
from .metrics import clean
from .run_local import PeakGpu
from .sets import read_set_a, read_set_b

BYTE = re.compile(r"^<0x([0-9A-Fa-f]{2})>$")
SPECIAL = re.compile(r"^<\|[^|]*\|>$")       # decoder control tokens such as <|eot|>: not speech, dropped
LOCALHOST = ("127.0.0.1", "localhost", "[::1]")


def boost_words(bench: dict, condition: str) -> list[str]:
    """Condition "prompt" = boost the words of the pipeline's initial prompt (เอ่อ อ่า อืม เอิ่ม); otherwise none."""
    if bench["conditions"][condition]["initial_prompt"] == "none":
        return []
    return asr_settings(bench)["initial_prompt"].split()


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
    """Server tokens [{text, start, end}] -> pieces [{word, start_s, end_s, probability}] and how many got a borrowed time."""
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


def post(url: str, wav: Path, params: dict, timeout: float = 600) -> dict:
    query = urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(f"{url}/v1/transcribe?{query}", data=wav.read_bytes(), method="POST",
                                 headers={"Content-Type": "audio/wav"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if err.code == 503 and attempt < 4:   # busy: the server asks to retry
                time.sleep(2)
                continue
            raise SystemExit(f"{wav.name}: HTTP {err.code} {err.read().decode('utf-8', 'replace')[:300]}") from err
    raise SystemExit(f"{wav.name}: server stayed busy")


def params_for(c: dict, boost: list[str]) -> dict:
    p = {"mode": c["mode"], "lang": "th", "timestamps": "token"}
    if c.get("decode"):
        p["decode"] = c["decode"]
    if boost:
        p["word_boost"] = json.dumps(boost, ensure_ascii=False)
    return p


def run_candidate(c: dict, items: list[tuple[str, Path]], out: Path, url: str, boost: list[str]) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    todo = [(clip, wav) for clip, wav in items if not (out / f"{clip}.json").exists()]
    params = params_for(c, boost)
    borrowed = tokens_total = capped = mismatched = 0
    with PeakGpu() as gpu:
        for n, (clip, wav) in enumerate(todo, start=1):
            start = time.perf_counter()
            res = post(url, wav, params)
            spent = time.perf_counter() - start
            pieces, lent = token_pieces(res.get("token_times") or [])
            borrowed, tokens_total = borrowed + lent, tokens_total + len(pieces)
            capped += sum(1 for s in res.get("segments", []) if s.get("capped"))
            same = clean("".join(p["word"] for p in pieces)) == clean(res.get("text", ""))
            mismatched += 0 if same else 1
            record = {"words": pieces, "audio_s": round(res["audio_seconds"], 2), "transcribe_s": round(spent, 2),
                      "text": res.get("text", ""), "pieces_match_text": same,
                      "capped_windows": sum(1 for s in res.get("segments", []) if s.get("capped")),
                      "align_ok": res.get("align_ok")}
            (out / f"{clip}.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            print(f"{c['id']} {n}/{len(todo)} {clip} {record['transcribe_s']} s", flush=True)
    previous = json.loads((out / "run.json").read_text(encoding="utf-8")) if (out / "run.json").exists() else {}
    peaks = [p for p in (previous.get("peak_gpu_mb"), gpu.peak) if p is not None]
    with urllib.request.urlopen(f"{url}/health", timeout=10) as resp:
        health = json.loads(resp.read().decode("utf-8"))
    info = {"candidate": c["id"], "model": c["model"], "server": url, "health": health, "params": params,
            "word_times": "derived_from_tokens (CTC head, 80 ms); accuracy not measured",
            "peak_gpu_mb": max(peaks) if peaks else None,
            "pieces_borrowed_time": previous.get("pieces_borrowed_time", 0) + borrowed,
            "pieces": previous.get("pieces", 0) + tokens_total,
            "capped_windows": previous.get("capped_windows", 0) + capped,
            "clips_text_mismatch": previous.get("clips_text_mismatch", 0) + mismatched}
    (out / "run.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--set", choices=["a", "b"], default="a")
    ap.add_argument("--only", required=True, help="comma-separated local_server candidate ids, e.g. L7,L8")
    ap.add_argument("--limit", type=int, help="first N clips only (smoke test)")
    ap.add_argument("--condition", default="prompt", help="prompt (word boost of the filler words) | noprompt")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    args = ap.parse_args(argv)
    if urllib.parse.urlparse(args.url).hostname not in [h.strip("[]") for h in LOCALHOST]:
        raise SystemExit("participant audio stays on this computer: --url must be 127.0.0.1 / localhost")
    bench = load_bench()
    if args.condition not in bench["conditions"]:
        raise SystemExit(f"--condition must be one of {', '.join(bench['conditions'])}")
    out = run_folder(args.out, bench)
    if args.set == "a":
        items = [(t.clip_id, t.wav) for t in read_set_a(set_a_root(bench), bench["set_a"]["takes"])]
    else:
        items = [(c.clip_id, c.wav) for c in read_set_b(set_b_manifest(bench))]
    items = items[: args.limit] if args.limit else items
    boost = boost_words(bench, args.condition)
    for cid in args.only.split(","):
        c = candidate(bench, cid.strip())
        if c["kind"] != "local_server":
            raise SystemExit(f"{cid} is not a local_server candidate (kind {c['kind']})")
        info = run_candidate(c, items, condition_folder(out, c["id"], args.set, bench, args.condition), args.url, boost)
        print(json.dumps({k: v for k, v in info.items() if k != "health"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
