"""95% confidence intervals for the set A numbers, resampling speakers (D-079).

    python -m research.asr_bench.bootstrap --run <run folder> [--rounds 10000] [--seed 79] [--also L7:L8,L7:L9]

Speakers are drawn with replacement (each round has as many speakers as the data); every drawn speaker brings all of
their takes. Counts are summed inside a round exactly like the main number (CER = edits / characters, filler recall =
hits / scripted fillers), so the main number is what a round with every speaker once gives. Differences are paired:
both models are scored on the same drawn speakers. Writes <run>/bootstrap.csv (one row per model) and
<run>/bootstrap_pairs.csv (each model against the current model L1, then any --also pairs).
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

from .common import (
    condition_folder,
    filler_spec,
    load_bench,
    read_transcripts,
    set_a_root,
)
from .metrics import score_set_a
from .score import LOCAL
from .sets import read_set_a

BASELINE = "L1"


def per_speaker(takes, words: dict, spec: dict, pad: float) -> dict[str, dict]:
    """speaker -> summed counts (edits, chars, filler_hit, filler_ref) over that speaker's takes."""
    out: dict[str, dict] = {}
    for take in takes:
        s = score_set_a([take], words, spec, pad)
        acc = out.setdefault(take.speaker, {"edits": 0, "chars": 0, "filler_hit": 0, "filler_ref": 0})
        for k in acc:
            acc[k] += s[k]
    return out


def ratios(counts: list[dict]) -> tuple[float | None, float | None]:
    edits, chars = sum(c["edits"] for c in counts), sum(c["chars"] for c in counts)
    hit, ref = sum(c["filler_hit"] for c in counts), sum(c["filler_ref"] for c in counts)
    return (edits / chars if chars else None), (hit / ref if ref else None)


def interval(values: list[float]) -> tuple[float, float]:
    v = sorted(x for x in values if x is not None)
    return v[int(0.025 * (len(v) - 1))], v[int(0.975 * (len(v) - 1))]


def load_models(run: Path, bench: dict) -> dict[str, dict[str, dict]]:
    """row id (L1, L1-noprompt, ...) -> speaker counts, for every local model with all set A takes."""
    spec, pad = filler_spec(bench), bench["set_a"]["window_pad_s"]
    takes = read_set_a(set_a_root(bench), bench["set_a"]["takes"])
    models = {}
    for c in bench["candidates"]:
        if c["kind"] not in LOCAL:
            continue
        for cond in bench["conditions"]:
            folder = condition_folder(run, c["id"], "a", bench, cond)
            words = read_transcripts(folder) if folder.is_dir() else {}
            if all(t.clip_id in words for t in takes):
                models[c["id"] if cond == "prompt" else f"{c['id']}-{cond}"] = per_speaker(takes, words, spec, pad)
    return models


def compare(mid: str, counts: dict, vs: str, base: dict, draws: list, speakers: list) -> dict:
    """Paired difference mid - vs over the same drawn speakers, plus how many speakers each way."""
    dc, dr = [], []
    for d in draws:
        c1, r1 = ratios([counts[s] for s in d])
        c0, r0 = ratios([base[s] for s in d])
        dc.append(c1 - c0)
        dr.append(None if r1 is None or r0 is None else r1 - r0)
    cer, rec = ratios(list(counts.values()))
    b_cer, b_rec = ratios(list(base.values()))
    own = {s: (ratios([counts[s]])[1], ratios([base[s]])[1]) for s in speakers}
    both = [(a, b) for a, b in own.values() if a is not None and b is not None]
    return {"id": mid, "vs": vs, "d_cer": cer - b_cer, "d_cer_lo": interval(dc)[0], "d_cer_hi": interval(dc)[1],
            "d_recall": None if rec is None else rec - b_rec, "d_recall_lo": interval(dr)[0],
            "d_recall_hi": interval(dr)[1], "speakers_recall_higher": f"{sum(a > b for a, b in both)}/{len(speakers)}",
            "speakers_recall_lower": f"{sum(a < b for a, b in both)}/{len(speakers)}"}


def run_bootstrap(models: dict[str, dict[str, dict]], rounds: int, seed: int,
                  also: list[tuple[str, str]] = ()) -> tuple[list[dict], list[dict]]:
    """Every model against BASELINE, then each (model, other) in also: e.g. the chosen mode against the modes the
    tie rule set aside."""
    rng = random.Random(seed)
    speakers = sorted(next(iter(models.values())))
    draws = [[rng.choice(speakers) for _ in speakers] for _ in range(rounds)]
    rows, pairs = [], []
    for mid, counts in models.items():
        cer, rec = ratios(list(counts.values()))
        cers, recs = zip(*(ratios([counts[s] for s in d]) for d in draws), strict=True)
        rows.append({"id": mid, "cer": cer, "cer_lo": interval(cers)[0], "cer_hi": interval(cers)[1],
                     "filler_recall": rec, "recall_lo": interval(recs)[0], "recall_hi": interval(recs)[1]})
        if mid != BASELINE and BASELINE in models:
            pairs.append(compare(mid, counts, BASELINE, models[BASELINE], draws, speakers))
    for mid, vs in also:
        pairs.append(compare(mid, models[mid], vs, models[vs], draws, speakers))
    return rows, pairs


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        out = csv.DictWriter(handle, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--rounds", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=79)
    ap.add_argument("--also", default="", help="extra pairs id:vs, comma-separated, e.g. L7:L8,L7:L9")
    args = ap.parse_args(argv)
    run = args.run.resolve()
    also = [tuple(p.split(":")) for p in args.also.split(",") if p]
    rows, pairs = run_bootstrap(load_models(run, load_bench()), args.rounds, args.seed, also)
    write_csv(run / "bootstrap.csv", rows)
    if pairs:
        write_csv(run / "bootstrap_pairs.csv", pairs)
    for r in pairs:
        print(r)


if __name__ == "__main__":
    main()
