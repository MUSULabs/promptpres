"""Score a benchmark run folder and apply the selection rule fixed in candidates.yaml (D-079).

    python -m research.asr_bench.score --run <run folder>

Writes <run>/results.csv and <run>/report.md: totals per model only, no participant text.
How each number is computed: research/asr_bench/metrics.py.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .common import (
    condition_folder,
    filler_spec,
    load_bench,
    read_transcripts,
    set_a_root,
    set_b_manifest,
)
from .metrics import choose, score_set_a, score_set_b
from .sets import read_set_a, read_set_b

COLUMNS = ["id", "name", "kind", "condition", "a_takes", "cer", "cer_t0", "filler_recall", "filler_hit", "filler_ref",
           "false_fillers_per_min", "um_ack_kept", "rtf", "peak_gpu_mb", "word_timestamps",
           "b_clips", "b_cer", "b_filler_recall", "b_filler_precision", "gate"]
LOCAL = {"local", "local_server"}   # models that run on this computer: the selection rule applies to them


def timing(folder: Path) -> tuple[float | None, bool]:
    """(transcribe time / audio time, every word has a start and end time)."""
    audio = spent = 0.0
    timed = True
    for f in folder.glob("*.json"):
        if f.name == "run.json":
            continue
        rec = json.loads(f.read_text(encoding="utf-8"))
        audio, spent = audio + rec["audio_s"], spent + rec["transcribe_s"]
        timed = timed and all(w.get("start_s") is not None and w.get("end_s") is not None for w in rec["words"])
    return (round(spent / audio, 3) if audio else None), timed


def fmt(value) -> str:
    if value is None:
        return "–"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def score_one(row: dict, a: Path, b: Path, takes, spec, bench: dict, clips_b) -> list | None:
    """Fill one (model, condition) row from its set A and set B folders; returns the set B clips read so far."""
    if a.is_dir():
        done = read_transcripts(a)
        scored = [t for t in takes if t.clip_id in done]
        if len(scored) < len(takes):
            row["gate"] = f"set A incomplete ({len(scored)}/{len(takes)} takes)"
        s = score_set_a(scored, done, spec, bench["set_a"]["window_pad_s"])
        row |= {"a_takes": s["takes"], **{k: s[k] for k in ("cer", "cer_t0", "filler_recall", "filler_hit",
                                                           "filler_ref", "false_fillers_per_min", "um_ack_kept")}}
        row["rtf"], row["word_timestamps"] = timing(a)
        info = json.loads((a / "run.json").read_text(encoding="utf-8")) if (a / "run.json").exists() else {}
        row["peak_gpu_mb"] = info.get("peak_gpu_mb")
        speed = a.parent / "speed.json"       # server model re-timed alone (speed.py): replaces the shared-server timing
        if speed.exists():
            sp = json.loads(speed.read_text(encoding="utf-8"))
            row["rtf"], row["peak_gpu_mb"] = sp["rtf"], sp["peak_gpu_mb"]
    if b.is_dir():
        clips_b = clips_b if clips_b is not None else read_set_b(set_b_manifest(bench))
        done = read_transcripts(b)
        s = score_set_b([c for c in clips_b if c.clip_id in done], done, spec)
        row |= {"b_clips": s["clips"], "b_cer": s["cer"], "b_filler_recall": s["filler_recall"],
                "b_filler_precision": s["filler_precision"]}
    return clips_b


def score_run(run: Path, bench: dict) -> tuple[list[dict], str | None]:
    """One row per (model, decoding condition); id L1 = with the pipeline prompt, L1-noprompt = without."""
    spec = filler_spec(bench)
    takes = read_set_a(set_a_root(bench), bench["set_a"]["takes"])
    clips_b = None
    rows = []
    for c in bench["candidates"]:
        for cond in bench["conditions"]:
            row = {"id": c["id"] if cond == "prompt" else f"{c['id']}-{cond}", "name": c["name"],
                   "kind": c["kind"], "condition": cond}
            a, b = (condition_folder(run, c["id"], data_set, bench, cond) for data_set in ("a", "b"))
            clips_b = score_one(row, a, b, takes, spec, bench, clips_b)
            if a.is_dir() or b.is_dir():
                rows.append(row)
    local = [r for r in rows if r["kind"] in LOCAL and "a_takes" in r and "gate" not in r]
    winner, _ = choose(local, bench)
    for r in rows:
        r.setdefault("gate", "not a local set A candidate" if r["kind"] not in LOCAL else "not run")
    return rows, winner


def write(run: Path, bench: dict, rows: list[dict], winner: str | None) -> None:
    with (run / "results.csv").open("w", encoding="utf-8", newline="") as handle:
        out = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        out.writeheader()
        out.writerows(rows)
    lines = [f"# ASR benchmark {bench['version']} (D-079)", "",
             ("Totals per model. CER = character error rate on the scripted text (lower is better). "
              "Filler recall = scripted filled pauses the S3 rule counted (higher is better). "
              "RTF = transcribe time / audio time on this computer."), "",
             ("| id | model | prompt | takes | CER | CER T0 | filler recall | false fillers/min | อืม kept | RTF | GPU MB "
              "| set B CER | set B filler recall | gate |"),
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| " + " | ".join(fmt(r.get(k)) for k in (
            "id", "name", "condition", "a_takes", "cer", "cer_t0", "filler_recall", "false_fillers_per_min", "um_ack_kept",
            "rtf", "peak_gpu_mb", "b_cer", "b_filler_recall", "gate")) + " |")
    local_all = [f"{c['id']}{'' if cond == 'prompt' else '-' + cond}" for c in bench["candidates"]
                 if c["kind"] in LOCAL for cond in bench["conditions"]]
    local_done = [r["id"] for r in rows if r["kind"] in LOCAL and r.get("a_takes") and
                  not str(r.get("gate", "")).startswith("set A incomplete")]
    if len(local_done) < len(local_all):
        missing = [i for i in local_all if i not in local_done]
        verdict = (f"Incomplete: {len(local_done)} of {len(local_all)} local (model, prompt) runs complete; "
                   f"missing {', '.join(missing)}; no model is chosen yet.")
    else:
        verdict = f"Chosen by the rule in candidates.yaml ({bench['version']}): **{winner or 'none passed the gates'}**"
    lines += ["", verdict, "",
              "Not tested, with the reason:"]
    lines += [f"- {t['name']}: {t['reason']}" for t in bench["not_tested"]]
    (run / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", type=Path, required=True)
    args = ap.parse_args(argv)
    bench = load_bench()
    rows, winner = score_run(args.run.resolve(), bench)
    write(args.run.resolve(), bench, rows, winner)
    print((args.run / "report.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
