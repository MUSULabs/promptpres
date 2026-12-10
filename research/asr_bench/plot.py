"""Two thesis figures from a scored run (D-079): accuracy against filler recall, and speed / GPU memory.

    python -m research.asr_bench.plot --run <run folder> --out <figures folder>

Reads <run>/results.csv (score.py) and <run>/bootstrap.csv (bootstrap.py). Totals only, no participant text.
  ch4_09_asr_cer_vs_filler.png  x = CER, y = filler recall, bars = 95% CI over speakers, one point per (model, prompt)
  ch4_10_asr_speed_memory.png   RTF and peak GPU MB without the prompt, two panels (one axis each), gate lines
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .common import load_bench

FONT = "TH Sarabun New"           # the thesis font
SHORT = {"L1": "large-v3", "L2": "large-v3-turbo", "L3": "Thonburian", "L4": "Typhoon", "L5": "Pathumma",
         "L7": "VISAI Flash", "L8": "VISAI Normal", "L9": "VISAI Performance"}
FAMILY = {"L1": "#257de0", "L2": "#f47230", "L3": "#00b894", "L4": "#f2a600", "L5": "#ee7fac",
          "L7": "#6a4ce2", "L8": "#6a4ce2", "L9": "#6a4ce2"}     # categorical slots in fixed order; VISAI = one hue
MARKER = {"L7": "s", "L8": "D", "L9": "^"}                       # the three VISAI modes differ by shape
# Label placement (dx, dy points, alignment) where points sit close together; others go up-right.
LABEL_AT = {"L7": (-10, -16, "right"), "L8": (10, 6, "left"), "L9": (-10, 8, "right"),
            "L3-noprompt": (-10, 8, "right")}
INK, MUTED, GRID = "#1b1b1f", "#6b6b73", "#e4e4e8"
LIGHT = {"#f2a600", "#ee7fac"}                                    # fills too light for white text
plt.rcParams["font.family"] = FONT


def num(v: str):
    return float(v) if v not in ("", None) else None


def read(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8") as handle:
        return {r["id"]: r for r in csv.DictReader(handle)}


def style(ax) -> None:
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=15)


def base(rid: str) -> str:
    return rid.split("-")[0]


def accuracy_figure(rows: dict, ci: dict, winner: str | None, max_cer: float, out: Path) -> list[str]:
    fig, ax = plt.subplots(figsize=(8.6, 5.6), dpi=200)
    style(ax)
    left_out, same = [], []
    shown = [num(r["cer"]) for r in rows.values() if num(r["cer"]) is not None and num(r["cer"]) <= max_cer]
    right_edge = max(shown) if shown else max_cer
    for rid, r in rows.items():
        cer, rec = num(r["cer"]), num(r["filler_recall"])
        if cer is None or rec is None or base(rid) not in SHORT:
            continue
        if cer > max_cer:                                     # failed the CER gate (repeated syllables): off the scale
            left_out.append(f"{SHORT[base(rid)]} ({'ใส่' if rid == base(rid) else 'ไม่ใส่'}ข้อความนำ) CER {cer:.0%}")
            continue
        colour, prompt = FAMILY[base(rid)], rid == base(rid)
        twin = rows.get(base(rid))
        if not prompt and twin and (twin["cer"], twin["filler_recall"]) == (r["cer"], r["filler_recall"]):
            same.append(SHORT[base(rid)])                     # identical output with and without: one point
            continue
        c = ci.get(rid, {})
        xerr = [[cer - num(c["cer_lo"])], [num(c["cer_hi"]) - cer]] if c else None
        yerr = [[rec - num(c["recall_lo"])], [num(c["recall_hi"]) - rec]] if c else None
        ax.errorbar(cer, rec, xerr=xerr, yerr=yerr, fmt="none", ecolor=colour, elinewidth=1.2, alpha=0.55, zorder=2)
        ax.plot(cer, rec, MARKER.get(base(rid), "o"), markersize=9, zorder=3, markeredgewidth=1.8,
                markerfacecolor=colour if prompt else "white", markeredgecolor=colour)
        label = SHORT[base(rid)]
        if rid == "L1":
            label += " (ระบบเดิม)"
        if rid == winner:
            label += " (กฎเลือก)"
        near_right = cer > right_edge - 0.25 * (right_edge - min(shown))
        dx, dy, ha = LABEL_AT.get(rid, (-8, 6, "right") if near_right else (8, 6, "left"))
        ax.annotate(label, (cer, rec), xytext=(dx, dy), textcoords="offset points", fontsize=14, color=INK, ha=ha)
    ax.set_xlabel("CER อัตราการถอดผิดระดับตัวอักษร (ต่ำดี)", fontsize=16, fontfamily=FONT, color=INK)
    ax.set_ylabel("อัตราการเก็บคำเติม (สูงดี)", fontsize=16, fontfamily=FONT, color=INK)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_ylim(-0.03, 1.0)
    filled = plt.Line2D([], [], marker="o", linestyle="", markersize=9, markerfacecolor=MUTED, markeredgecolor=MUTED,
                        label="ใส่ข้อความนำ (VISAI: เพิ่มน้ำหนักคำเติม)")
    hollow = plt.Line2D([], [], marker="o", linestyle="", markersize=9, markerfacecolor="white",
                        markeredgecolor=MUTED, markeredgewidth=1.8, label="ไม่ใส่")
    ax.legend(handles=[filled, hollow], loc="center right", frameon=False, prop={"family": FONT, "size": 14})
    notes = []
    if same:
        notes.append("เพิ่มน้ำหนักคำเติมกับไม่เพิ่มได้ผลเท่ากันทุกค่า จึงแสดงจุดเดียว: " + ", ".join(same))
    if left_out:
        notes.append("ไม่แสดง (ไม่ผ่านเงื่อนไข CER): " + "; ".join(left_out))
    for k, note in enumerate(notes):
        ax.text(0.0, -0.2 - 0.045 * k, note, transform=ax.transAxes, fontsize=12, color=MUTED, fontfamily=FONT)
    fig.tight_layout()
    fig.savefig(out, facecolor="white")
    plt.close(fig)
    return left_out


def speed_figure(rows: dict, gates: dict, out: Path, note: str | None = None) -> None:
    ids = [rid for rid in rows if base(rid) in SHORT and num(rows[rid]["rtf"]) is not None and rid == f"{base(rid)}-noprompt"]
    # Speed is read without the prompt: a prompt that makes a model loop (Typhoon) inflates its time.
    labels = [SHORT[base(i)] for i in ids]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4.6), dpi=200, sharey=True)
    for ax, key, gate, title in ((a1, "rtf", gates["max_rtf_gtx1650"], "RTF บน GTX 1650 (ต่ำดี)"),
                                 (a2, "peak_gpu_mb", gates["max_gpu_mb"], "หน่วยความจำ GPU สูงสุด (MB)")):
        style(ax)
        ax.grid(axis="y", visible=False)
        values = [num(rows[i][key]) or 0 for i in ids]
        ax.barh(range(len(ids)), values, color=[FAMILY[base(i)] for i in ids], height=0.6)
        ax.axvline(gate, color=INK, linewidth=1.2, linestyle="--")
        ax.text(gate, -0.62, f"เงื่อนไข ≤ {gate:g}", fontsize=14, color=INK, ha="center", va="bottom")
        for y, v in enumerate(values):
            text = (f"{v:.2f}" if v >= 0.01 else f"{v:.3f}") if key == "rtf" else f"{v:,.0f}"
            inside = v > 0.8 * gate                           # near the gate line: write the value inside the bar
            ax.text(v, y, f"{text} " if inside else f" {text}", va="center", ha="right" if inside else "left",
                    fontsize=13, color=INK if not inside or FAMILY[base(ids[y])] in LIGHT else "white", fontfamily=FONT)
        ax.set_title(title, fontsize=17, color=INK, pad=26)
        ax.set_xlim(0, max(max(values), gate) * 1.25)
    a1.set_yticks(range(len(ids)), labels, fontfamily=FONT, fontsize=14)
    a1.invert_yaxis()
    fig.tight_layout()
    if note:
        fig.subplots_adjust(bottom=0.16)
        fig.text(0.01, 0.015, note, fontsize=12, color=MUTED, fontfamily=FONT)
    fig.savefig(out, facecolor="white")
    plt.close(fig)


def spill_note(run: Path, bench: dict) -> str | None:
    """Server models are timed alone (speed.py). The bars show dedicated GPU memory; what spilled into shared system
    memory is said under the figure, read from each <run>/<id>/speed.json."""
    spills = []
    for c in bench["candidates"]:
        f = run / c["id"] / "speed.json"
        if c["kind"] == "local_server" and f.exists():
            shared = json.loads(f.read_text(encoding="utf-8")).get("peak_shared_mb") or 0
            if shared >= 100:
                spills.append(f"{SHORT.get(c['id'], c['id'])} {shared / 1024:.1f} GB")
    return ("ไม่จำกัดหน่วยความจำ แบบจำลองบนเซิร์ฟเวอร์ใช้หน่วยความจำ GPU เต็มการ์ดและล้นไปใช้หน่วยความจำระบบ: "
            + ", ".join(spills)) if spills else None


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--winner", help="row id the rule chose (from report.md)")
    args = ap.parse_args(argv)
    bench = load_bench()
    rows = read(args.run / "results.csv")
    ci = read(args.run / "bootstrap.csv") if (args.run / "bootstrap.csv").exists() else {}
    args.out.mkdir(parents=True, exist_ok=True)
    left = accuracy_figure(rows, ci, args.winner, bench["gates"]["max_cer"], args.out / "ch4_09_asr_cer_vs_filler.png")
    note = spill_note(args.run, bench)
    speed_figure(rows, bench["gates"], args.out / "ch4_10_asr_speed_memory.png", note)
    print("left out of figure 1:", left or "none")


if __name__ == "__main__":
    main()
