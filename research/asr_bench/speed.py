"""Time each server model alone, with only its own mode loaded (D-079 bench v1.2, re-timing of 10 Dec 2026).

    python -m research.asr_bench.speed --run <run folder> --only L7,L8,L9 [--repeats 2]

Why: run_server.py timed L7-L9 against one server that held all three modes at once. Its clip times jumped between
a fast and a slow state (the same clip took ~1 s in one run and ~8 s in the other), and the GPU memory sat at the
4 GB card's limit, where Windows can move GPU memory into ordinary RAM without nvidia-smi showing it. The tie rule
picks the lower RTF, so it needs a clean number.

For each candidate this script:
  1. starts the VISAI server with only that candidate's mode and decode (`--modes`, `--decodes`) on 127.0.0.1;
  2. sends the first 2 takes once as a warm-up (not counted);
  3. sends every set A take `--repeats` times, without word boost (boost does not change the text, see the report);
  4. samples GPU memory of the server's processes every second from the Windows counters
     `\\GPU Process Memory(*)\\Dedicated Usage` and `Shared Usage` (shared = GPU memory kept in ordinary RAM),
     and the whole card with nvidia-smi as before;
  5. stops the server and writes <run>/<candidate>/speed.json.

score.py uses speed.json, when present, for that candidate's RTF and peak GPU MB in both conditions.
RTF = all transcribe time / all audio time over every repeat (the round trip through HTTP on this computer, as in
run_server.py). Audio never leaves the computer.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import time
import urllib.request
from pathlib import Path

from .common import CODE, candidate, condition_folder, load_bench, set_a_root
from .run_local import PeakGpu
from .run_server import params_for, post
from .sets import read_set_a

URL = "http://127.0.0.1:8000"
WARMUP = 2
COUNTERS = ("'\\GPU Process Memory(*)\\Dedicated Usage','\\GPU Process Memory(*)\\Shared Usage'")
PID = re.compile(r"\(pid_(\d+)_")


def server_command(c: dict, extra: list[str] = ()) -> tuple[list[str], Path]:
    """The server's own Python 3.12 venv lives next to its folder (models/visai/.venv)."""
    server = CODE / c["server"]
    python = server.parent / ".venv" / "Scripts" / "python.exe"
    decode = c.get("decode") or "greedy"
    cmd = [str(python), "-m", "speech_server", "serve", "--model", str(CODE / c["model"]), "--device", "cuda",
           "--host", "127.0.0.1", "--port", "8000", "--mode", c["mode"], "--modes", c["mode"],
           "--decode", decode, "--decodes", decode, "--no-auth", *extra]
    return cmd, server


def wait_health(timeout: float = 600) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"{URL}/health", timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except OSError:
            time.sleep(3)
    raise SystemExit("server did not answer /health")


def start_sampler(path: Path) -> subprocess.Popen:
    """One PowerShell that prints every counter sample about once a second: time, counter path, bytes.
    Get-Counter is called anew each round: with -Continuous the (*) list of processes is fixed when it starts, so
    the server, which starts later, would never be sampled."""
    script = (f"while ($true) {{ Get-Counter -Counter {COUNTERS} -MaxSamples 1 -ErrorAction SilentlyContinue | "
              "ForEach-Object { $t = $_.Timestamp.ToString('o'); $_.CounterSamples | ForEach-Object { "
              "'{0}|{1}|{2}' -f $t, $_.Path, [int64]$_.CookedValue } }; Start-Sleep -Milliseconds 500 }")
    # '|' : never in a counter path
    return subprocess.Popen(["powershell", "-NoProfile", "-Command", script], stdout=path.open("w", encoding="utf-8"),
                            stderr=subprocess.DEVNULL)


def read_samples(path: Path) -> list[tuple[str, int, str, int]]:
    """(time, pid, 'dedicated' | 'shared', bytes) for every sampled process."""
    out = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split("|")
        m = PID.search(parts[1]) if len(parts) == 3 else None
        if m and parts[2].lstrip("-").isdigit():
            out.append((parts[0], int(m.group(1)), "shared" if "shared usage" in parts[1].lower() else "dedicated",
                        int(parts[2])))
    return out


def server_peaks(samples, before: set[int]) -> tuple[int, int]:
    """Peak MB (dedicated, shared) summed over processes that were not on the GPU before the server started.
    A Windows venv python.exe starts the real interpreter as a child, so the server's pid is not known up front."""
    per_time: dict[tuple[str, str], int] = {}
    for t, pid, kind, value in samples:
        if pid not in before:
            per_time[(t, kind)] = per_time.get((t, kind), 0) + value
    peak = {k: max((v for (_, kk), v in per_time.items() if kk == k), default=0) for k in ("dedicated", "shared")}
    return round(peak["dedicated"] / 2**20), round(peak["shared"] / 2**20)


def scored_texts(run: Path, cid: str, bench: dict) -> dict[str, str]:
    """clip_id -> text of the scored no-prompt run, to check that a timing setting gives the same transcript."""
    folder = condition_folder(run, cid, "a", bench, "noprompt")
    return {f.stem: json.loads(f.read_text(encoding="utf-8")).get("text", "") for f in folder.glob("*.json")
            if f.name != "run.json"}


def time_candidate(c: dict, takes, repeats: int, out: Path, extra: list[str] = (), name: str = "speed",
                   scored: dict[str, str] | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    log, samples_file = out / f"{name}_server.log", out / f"{name}_gpu_samples.tsv"
    sampler = start_sampler(samples_file)
    while not read_samples(samples_file):                       # wait for the first sample: who was there before
        time.sleep(1)
    before = {pid for _, pid, _, _ in read_samples(samples_file)}
    cmd, cwd = server_command(c, list(extra))
    server = subprocess.Popen(cmd, cwd=cwd, stdout=log.open("w", encoding="utf-8"), stderr=subprocess.STDOUT)
    try:
        health = wait_health()
        params = params_for(c, [])
        for t in takes[:WARMUP]:
            post(URL, t.wav, params)
        clips = []
        with PeakGpu() as card:
            for r in range(repeats):
                for t in takes:
                    start = time.perf_counter()
                    res = post(URL, t.wav, params)
                    clips.append({"repeat": r + 1, "clip_id": t.clip_id, "audio_s": round(res["audio_seconds"], 2),
                                  "transcribe_s": round(time.perf_counter() - start, 3)})
                    if scored and t.clip_id in scored:
                        clips[-1]["same_text_as_scored"] = res.get("text", "") == scored[t.clip_id]
                    print(f"{c['id']} repeat {r + 1} {t.clip_id} {clips[-1]['transcribe_s']} s", flush=True)
    finally:
        subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"], capture_output=True, check=False)
        time.sleep(2)
        sampler.kill()
    dedicated, shared = server_peaks(read_samples(samples_file), before)
    if dedicated == 0:                                          # a GPU server always holds memory: the sampler missed it
        raise SystemExit(f"{c['id']}: no GPU memory sampled for the server processes, see {samples_file}")
    per_repeat = [sum(x["transcribe_s"] for x in clips if x["repeat"] == r + 1) /
                  sum(x["audio_s"] for x in clips if x["repeat"] == r + 1) for r in range(repeats)]
    clip_rtf = sorted(x["transcribe_s"] / x["audio_s"] for x in clips)
    info = {"candidate": c["id"], "server_cmd": cmd[1:], "engines": health.get("engines"), "params": params,
            "warmup_takes": WARMUP, "repeats": repeats, "takes": len(takes),
            "rtf": round(sum(x["transcribe_s"] for x in clips) / sum(x["audio_s"] for x in clips), 3),
            "rtf_per_repeat": [round(v, 3) for v in per_repeat],
            "clip_rtf_median": round(statistics.median(clip_rtf), 3),
            "clip_rtf_p90": round(clip_rtf[int(0.9 * (len(clip_rtf) - 1))], 3),
            "peak_gpu_mb": dedicated, "peak_shared_mb": shared, "peak_card_mb_nvidia_smi": card.peak,
            "memory_source": "Windows counters GPU Process Memory, server processes only",
            "same_text_as_scored": f"{sum(x.get('same_text_as_scored', False) for x in clips)}/"
                                   f"{sum('same_text_as_scored' in x for x in clips)}", "clips": clips}
    (out / f"{name}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--only", required=True, help="comma-separated local_server candidate ids, e.g. L7,L8,L9")
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--server-args", default="", help="extra server flags, e.g. \"--gpu-mem-limit-mb 3000\"")
    ap.add_argument("--name", default="speed", help="output name: <run>/<id>/<name>.json (score.py reads speed.json)")
    args = ap.parse_args(argv)
    bench = load_bench()
    takes = read_set_a(set_a_root(bench), bench["set_a"]["takes"])
    for cid in args.only.split(","):
        c = candidate(bench, cid.strip())
        if c["kind"] != "local_server":
            raise SystemExit(f"{cid} is not a local_server candidate")
        info = time_candidate(c, takes, args.repeats, args.run / c["id"], args.server_args.split(), args.name,
                              scored_texts(args.run, c["id"], bench))
        print(json.dumps({k: v for k, v in info.items() if k != "clips"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
