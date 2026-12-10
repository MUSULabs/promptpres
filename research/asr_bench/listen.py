"""Blind listening check of the fillers a model counted where the script has none (D-079, follow-up of rule v1.1).

    python -m research.asr_bench.listen make  --run <run folder> --model L5 --condition prompt
    python -m research.asr_bench.listen score --run <run folder> --model L5 --condition prompt --answers <csv>

`make` cuts a short clip around every such filler ("detections") and the same number of matched control clips taken
from the same script lines at moments where the model counted nothing, shuffles them, and writes
<run>/listen/<id>/index.html. The page shows only clip numbers: the listener does not know which clips the model
flagged. Answers are saved from the page as a CSV. `score` joins that CSV with key.csv (written next to the page) and
reports how many detections and how many controls the listener heard as a filler.
Participants' audio: the kit stays in the private run folder and is opened from this computer only.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import wave
from pathlib import Path

import numpy as np

from research.private_output import PRIVATE_D071
from worker.extract.fillers import nonlexical_fillers
from worker.prep import load_wav

from .common import (
    AREA,
    condition_folder,
    filler_spec,
    load_bench,
    read_transcripts,
    set_a_root,
)
from .metrics import script_fillers
from .sets import read_set_a

CONTEXT_S = 1.0           # audio kept before and after each counted filler
CLEAR_S = 0.5             # a control clip (context included) has no counted filler this close
ANSWERS = ("yes", "no", "unsure")


def clean_steps(take, spec: dict):
    """Script lines with no filler written in them (the lines where any counted filler is a false one)."""
    return [s for s in take.steps
            if s.code != "FILLER" and not (s.code == "CONFUSER" and s.variant == "um_ack")
            and script_fillers(s.text, spec) == 0]


def find_spots(takes, words: dict, spec: dict, pad: float) -> list[dict]:
    """Every filler the S3 rule counted inside a clean script line (same windows as metrics.score_set_a)."""
    spots, seen = [], set()
    for take in takes:
        events = nonlexical_fillers(words[take.clip_id], spec)
        for step in clean_steps(take, spec):
            lo, hi = step.onset_s - pad, step.offset_s + pad
            for e in events:
                # Padded windows of neighbouring lines overlap: one counted filler gives one clip, never two.
                if lo <= e["start_s"] <= hi and (take.clip_id, e["start_s"]) not in seen:
                    seen.add((take.clip_id, e["start_s"]))
                    spots.append({"clip_id": take.clip_id, "start_s": e["start_s"], "end_s": e["end_s"],
                                  "model_wrote": e["text"], "kind": "detection", "line": (step.onset_s, step.offset_s)})
    return spots


def controls_for(spots: list[dict], takes, words: dict, spec: dict, rng: random.Random) -> list[dict]:
    """One control per detection: same take and script line, a moment with no counted filler, same clip length."""
    by_clip = {t.clip_id: t for t in takes}
    out = []
    for spot in spots:
        events = nonlexical_fillers(words[spot["clip_id"]], spec)
        length = spot["end_s"] - spot["start_s"]
        lines = [spot["line"]] + [(s.onset_s, s.offset_s) for s in clean_steps(by_clip[spot["clip_id"]], spec)]
        for lo, hi in lines:
            free = [t for t in np.arange(lo, max(lo, hi - length), 0.1)
                    if all(e["end_s"] < t - CONTEXT_S - CLEAR_S or e["start_s"] > t + length + CONTEXT_S + CLEAR_S
                           for e in events)          # the whole clip, context included, is clear of counted fillers
                    and all(abs(t - c["start_s"]) > 2 * CONTEXT_S + length for c in out
                            if c["clip_id"] == spot["clip_id"])]
            if free:
                start = float(rng.choice(free))
                out.append({"clip_id": spot["clip_id"], "start_s": round(start, 2), "end_s": round(start + length, 2),
                            "model_wrote": "", "kind": "control", "line": (lo, hi)})
                break
    return out


def write_clip(samples: np.ndarray, rate: int, start: float, end: float, path: Path) -> None:
    a, b = max(0, int((start - CONTEXT_S) * rate)), min(len(samples), int((end + CONTEXT_S) * rate))
    pcm = (np.clip(samples[a:b], -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


PAGE = """<!DOCTYPE html>
<html lang="th"><head><meta charset="utf-8"><title>ฟังเสียงเติม __KIT__</title>
<style>
body{font-family:system-ui,"Noto Sans Thai",sans-serif;max-width:760px;margin:24px auto;padding:0 16px;color:#1b1b1f}
h1{font-size:20px} .note{background:#f2f4ff;border-radius:10px;padding:12px 14px;line-height:1.6}
.row{display:flex;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid #e6e6ea}
.row b{width:44px} audio{height:32px}
button{border:1px solid #c9c9d2;background:#fff;border-radius:8px;padding:6px 10px;cursor:pointer;font:inherit}
button.on[data-a=yes]{background:#2823EF;color:#fff;border-color:#2823EF}
button.on[data-a=no]{background:#55555f;color:#fff;border-color:#55555f}
button.on[data-a=unsure]{background:#c8f04a;border-color:#a6c93a}
#bar{position:sticky;top:0;background:#fff;padding:10px 0;display:flex;gap:12px;align-items:center;border-bottom:2px solid #2823EF}
</style></head><body>
<h1>ฟังเสียงเติม (__N__ คลิป)</h1>
<p class="note">แต่ละคลิปยาวราว 3 วินาที ฟังแล้วตอบว่า <b>ได้ยินเสียงเติม</b> (เอ่อ อ่า อืม เอิ่ม) หรือไม่
คำว่า "เออ" ที่แปลว่าใช่ ไม่นับเป็นเสียงเติม ฟังซ้ำได้ ถ้าฟังไม่ชัดให้ตอบ "ไม่แน่ใจ"
คำตอบเก็บในเบราว์เซอร์นี้ระหว่างทำ เมื่อตอบครบให้กด "บันทึกผล" แล้วส่งไฟล์ที่ได้ให้ผู้ช่วย</p>
<div id="bar"><span id="count"></span><button id="save">บันทึกผล (CSV)</button></div>
<div id="list"></div>
<script>
const SPOTS = __SPOTS__, KEY = "listen-__KIT__";
const LABEL = {yes: "ได้ยินเสียงเติม", no: "ไม่ได้ยิน", unsure: "ไม่แน่ใจ"};
const answers = JSON.parse(localStorage.getItem(KEY) || "{}");
const list = document.getElementById("list");
for (const id of SPOTS) {
  const row = document.createElement("div"); row.className = "row";
  row.innerHTML = `<b>${id}</b><audio controls preload="none" src="${id}.wav"></audio>`;
  for (const a of Object.keys(LABEL)) {
    const b = document.createElement("button"); b.textContent = LABEL[a]; b.dataset.a = a;
    b.onclick = () => { answers[id] = a; localStorage.setItem(KEY, JSON.stringify(answers)); paint(); };
    row.appendChild(b);
  }
  row.dataset.id = id; list.appendChild(row);
}
function paint() {
  for (const row of list.children) for (const b of row.querySelectorAll("button"))
    b.classList.toggle("on", answers[row.dataset.id] === b.dataset.a);
  document.getElementById("count").textContent = `ตอบแล้ว ${Object.keys(answers).length} จาก ${SPOTS.length}`;
}
document.getElementById("save").onclick = () => {
  const lines = ["spot,answer"].concat(SPOTS.map(id => `${id},${answers[id] || ""}`));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([lines.join("\\n") + "\\n"], {type: "text/csv"}));
  a.download = "answers___KIT__.csv"; a.click();
};
paint();
</script></body></html>
"""


def kit_folder(run: Path, cid: str, condition: str) -> Path:
    run = run.resolve()
    if not (run / "bench.json").exists() or not run.is_relative_to(PRIVATE_D071 / AREA):
        raise ValueError(f"{run} is not an asr_bench run folder")
    return run / "listen" / (cid if condition == "prompt" else f"{cid}-{condition}")


def make(run: Path, cid: str, condition: str, seed: int = 79) -> Path:
    bench = load_bench()
    spec, pad = filler_spec(bench), bench["set_a"]["window_pad_s"]
    takes = read_set_a(set_a_root(bench), bench["set_a"]["takes"])
    words = read_transcripts(condition_folder(run.resolve(), cid, "a", bench, condition))
    takes = [t for t in takes if t.clip_id in words]
    rng = random.Random(seed)
    spots = find_spots(takes, words, spec, pad)
    spots += controls_for(spots, takes, words, spec, rng)
    rng.shuffle(spots)
    out = kit_folder(run, cid, condition)
    if out.exists():
        raise ValueError(f"{out} already exists (answers may be in it): delete it first to rebuild")
    out.mkdir(parents=True)
    wavs = {t.clip_id: t.wav for t in takes}
    audio: dict[str, tuple[np.ndarray, int]] = {}
    for n, spot in enumerate(spots, start=1):
        spot["spot"] = f"S{n:02d}"
        if spot["clip_id"] not in audio:
            audio[spot["clip_id"]] = load_wav(wavs[spot["clip_id"]])
        write_clip(*audio[spot["clip_id"]], spot["start_s"], spot["end_s"], out / f"{spot['spot']}.wav")
    with (out / "key.csv").open("w", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=["spot", "kind", "clip_id", "start_s", "end_s", "model_wrote"],
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(spots)
    page = (PAGE.replace("__SPOTS__", json.dumps([s["spot"] for s in spots]))
            .replace("__KIT__", out.name).replace("__N__", str(len(spots))))
    (out / "index.html").write_text(page, encoding="utf-8")
    return out


def score(run: Path, cid: str, condition: str, answers: Path) -> dict:
    out = kit_folder(run, cid, condition)
    with (out / "key.csv").open(encoding="utf-8") as handle:
        key = {r["spot"]: r for r in csv.DictReader(handle)}
    with answers.open(encoding="utf-8-sig") as handle:
        given = {r["spot"]: r["answer"].strip() for r in csv.DictReader(handle)}
    result = {}
    for kind in ("detection", "control"):
        spots = [s for s in key if key[s]["kind"] == kind]
        counts = {a: sum(1 for s in spots if given.get(s) == a) for a in ANSWERS}
        counts["blank"] = len(spots) - sum(counts.values())
        result[kind] = {"clips": len(spots), **counts}
    (out / "summary.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=["make", "score"])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--condition", default="prompt")
    ap.add_argument("--answers", type=Path)
    args = ap.parse_args(argv)
    if args.action == "make":
        print(make(args.run, args.model, args.condition) / "index.html")
    else:
        if not args.answers:
            raise SystemExit("--answers <csv saved from the page> is needed")
        print(json.dumps(score(args.run, args.model, args.condition, args.answers), indent=1))


if __name__ == "__main__":
    main()
