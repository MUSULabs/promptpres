"""How close do a model's word start times come to where the voice starts after a pause? (D-079 bench v1.2)

    python -m research.asr_bench.onsets --run <run folder> --rows L7-noprompt,L1

S1 and S3 use word times (S1 leaves filler time out of speaking time; S3 shows evidence times and counts แบบ / คือ
only within 0.5 s of a filler). VISAI gives token times from its CTC head (80 ms frames), not word times, so this
checks them against a reference that does not come from any of the models: the speech segments of Silero VAD with
the pipeline's own settings (config/pipeline-v0.yaml `vad`, the same VAD that S1, S2 and T1 use).

Onset = the start of a VAD speech segment that follows at least MIN_GAP_S of silence. For each onset and each model,
the matched word is the FIRST word whose start is at or after the end of the silence before it (so a model that
writes more words is not favoured), and only if it starts within MAX_LAG_S of the onset; otherwise the onset counts
as missed. Reported per model: onsets matched, missed, the median signed difference (word start - onset; positive =
the model is late) and the share within 0.2 s and 0.5 s.

Limits: the VAD pads each segment by `speech_pad_ms` (30 ms), so an onset is up to 30 ms early. faster-whisper also
runs a Silero VAD before decoding (with other settings), which may help Whisper's word times line up with it.
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

import yaml
from faster_whisper.vad import VadOptions, get_speech_timestamps

from worker.prep import load_wav

from .common import CODE, condition_folder, load_bench, read_transcripts, set_a_root
from .sets import read_set_a

MIN_GAP_S = 0.5      # silence before an onset (pauses this long are clear in the VAD)
MAX_LAG_S = 1.5      # a word later than this after the onset is not the onset's word


def speech_segments(wav: Path, cfg: dict) -> list[tuple[float, float]]:
    samples, rate = load_wav(wav)
    opts = VadOptions(threshold=cfg["threshold"], min_speech_duration_ms=cfg["min_speech_ms"],
                      min_silence_duration_ms=cfg["min_silence_ms"], speech_pad_ms=cfg["speech_pad_ms"])
    return [(s["start"] / rate, s["end"] / rate) for s in get_speech_timestamps(samples, opts, sampling_rate=rate)]


def onsets(segments: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """(end of the silence before, onset) for every segment after a pause of at least MIN_GAP_S."""
    return [(segments[k - 1][1], segments[k][0]) for k in range(1, len(segments))
            if segments[k][0] - segments[k - 1][1] >= MIN_GAP_S]


def match(starts: list[float], points: list[tuple[float, float]]) -> list[float | None]:
    """Signed difference (first word start at or after the silence began - onset) per onset; None = missed."""
    out = []
    for silence_from, onset in points:
        first = next((s for s in starts if s >= silence_from), None)
        out.append(first - onset if first is not None and first - onset <= MAX_LAG_S else None)
    return out


def summary(diffs: list[float | None]) -> dict:
    got = [d for d in diffs if d is not None]
    if not got:
        return {"onsets": len(diffs), "matched": 0}
    a = [abs(d) for d in got]
    return {"onsets": len(diffs), "matched": len(got), "missed": len(diffs) - len(got),
            "median_signed_s": round(statistics.median(got), 3), "median_abs_s": round(statistics.median(a), 3),
            "within_0_2_s": round(sum(x <= 0.2 for x in a) / len(a), 3),
            "within_0_5_s": round(sum(x <= 0.5 for x in a) / len(a), 3)}


def folder_for(run: Path, row: str, bench: dict) -> Path:
    cid, _, cond = row.partition("-")
    return condition_folder(run, cid, "a", bench, cond or "prompt")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--rows", required=True, help="report row ids, e.g. L7-noprompt,L1")
    args = ap.parse_args(argv)
    bench = load_bench()
    cfg = yaml.safe_load((CODE / bench["pipeline_config"]).read_text(encoding="utf-8"))["vad"]
    takes = read_set_a(set_a_root(bench), bench["set_a"]["takes"])
    rows = [r.strip() for r in args.rows.split(",")]
    words = {r: read_transcripts(folder_for(args.run, r, bench)) for r in rows}
    diffs: dict[str, list] = {r: [] for r in rows}
    for t in takes:
        points = onsets(speech_segments(t.wav, cfg))
        for r in rows:
            diffs[r] += match(sorted(w["start_s"] for w in words[r][t.clip_id]), points)
    result = {"vad": cfg, "min_gap_s": MIN_GAP_S, "max_lag_s": MAX_LAG_S, "takes": len(takes),
              "rows": {r: summary(d) for r, d in diffs.items()}}
    (args.run / "onsets.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for r, s in result["rows"].items():
        print(r, s)


if __name__ == "__main__":
    main()
