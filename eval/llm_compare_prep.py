"""เตรียมข้อมูลเข้า eval.llm_compare จาก 8 คลิปประเมิน SC02 (D-091) และรวมเฉลย C2 ของผู้กรอก 2 คน

ทำงานในเครื่องเท่านั้น ไม่เรียก LLM และไม่ส่งข้อมูลออก

inputs  ต่อคลิป สร้าง data/eval/llm_compare_inputs/<session>/ ที่มี
            result.json      ผลรอบประเมินจริง (data/eval_sc02_v0_9) = การ์ดที่โค้ชได้เห็น
            topics.json      หัวข้อที่ยืนยันแล้ว 4 ข้อ (ชื่อหัวข้อ + ใจความจาก references/) = ข้อมูลเข้า C2
            transcript.json  บทถอดเสียงของคลิปนั้น
        รอบประเมินไม่ได้เก็บบทถอดเสียงไว้ จึงใช้ของ data/runs/<session> ถ้าค่า S1 S2 S3 ตรงกับรอบประเมินทุกตัว
        ไม่เช่นนั้นประมวลผลคลิปใหม่ในเครื่อง (ปิด LLM) แล้วใช้เมื่อค่า S1 S2 S3 ตรงกับรอบประเมินเท่านั้น
        ค่าตรงกันแปลว่าบทถอดเสียงคือชุดเดียวกับที่รอบประเมินใช้ ถ้าไม่ตรง สคริปต์หยุดและไม่เขียนคลิปนั้น
        สุดท้ายเขียน data/eval/inputs/llm_compare_clips.txt (ยังไม่มีบรรทัด consent: เจ้าของเติมเอง)
consensus  รวมเฉลย C2 ของผู้กรอก 2 คนที่กรอกแยกกันโดยไม่เห็นผลของระบบ
        ตรงกัน -> ใช้ป้ายนั้น · ไม่ตรง -> เว้นว่างและพิมพ์รายการให้สองคนคุยกันแล้วเติมเอง
        รายงานความสอดคล้อง (ร้อยละที่ตรง และ Cohen's kappa)

ตัวอย่าง (จากโฟลเดอร์ Code/promptpres)
    python -m eval.llm_compare_prep inputs
    python -m eval.llm_compare_prep consensus data/eval/inputs/gt_topics_eval8_A.csv \\
        data/eval/inputs/gt_topics_eval8_B.csv --out data/eval/inputs/gt_topics_eval8.csv
"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from eval import stats
from eval.run_sc02 import DEFAULT_ROOT, preflight
from eval.run_sc02 import OUT as EVAL_RUN
from eval.tables import REPO
from promptpres_shared.json_files import atomic_json, read_json

INPUTS = REPO / "data" / "eval" / "llm_compare_inputs"
RUNS = REPO / "data" / "runs"
CLIP_LIST = REPO / "data" / "eval" / "inputs" / "llm_compare_clips.txt"
SPEECH = ("S1", "S2", "S3")
LABELS = ("clear", "brief", "not_mentioned")


def speech_values(result: dict) -> dict:
    """S1-S3 values: all computed from the transcript and VAD, so equal values = the same transcript."""
    return {c["code"]: c.get("values") for c in result["criteria"] if c["code"] in SPEECH}


@contextmanager
def llm_off():
    """Pilot mode turns every LLM call off (settings.llm_enabled); restored afterwards."""
    old = {k: os.environ.get(k) for k in ("PROMPTPRES_MODE", "PROMPTPRES_PILOT_LLM")}
    os.environ["PROMPTPRES_MODE"] = "pilot"
    os.environ.pop("PROMPTPRES_PILOT_LLM", None)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def local_transcript(clip, settings) -> tuple[dict, dict]:
    """Analyse the clip again on this computer with the LLM off -> (transcript, result)."""
    from worker.pipeline import (
        run_session,  # heavy (MediaPipe, Whisper): only when needed
    )

    with llm_off(), TemporaryDirectory(dir=INPUTS.parent, prefix=".llm-prep-") as work:
        result = run_session(clip.video, clip.session_id, clip.target_s, run_root=Path(work), reuse=False,
                             topics=clip.topics, settings=settings)
        return read_json(Path(work) / clip.session_id / "transcript.json"), result


def prepare(root: Path = DEFAULT_ROOT, out: Path = INPUTS, runs: Path = RUNS, eval_run: Path = EVAL_RUN,
            clip_list: Path = CLIP_LIST, analyse=local_transcript) -> list[str]:
    from promptpres_shared.settings import analysis_settings

    settings = analysis_settings()
    done = []
    for clip in preflight(root):
        sid = clip.session_id
        official = read_json(eval_run / sid / "result.json")
        want = speech_values(official)
        source = "data/runs"
        dev = runs / sid
        if (dev / "transcript.json").is_file() and speech_values(read_json(dev / "result.json")) == want:
            transcript = read_json(dev / "transcript.json")
        else:
            print(f"{sid}: ไม่มีบทถอดเสียงที่ตรงกับรอบประเมิน ประมวลผลใหม่ในเครื่อง (ปิด LLM)", flush=True)
            transcript, again = analyse(clip, settings)
            source = "ประมวลผลใหม่ในเครื่อง"
            if speech_values(again) != want:
                raise ValueError(f"{sid}: ค่า S1 S2 S3 จากการประมวลผลใหม่ไม่ตรงกับรอบประเมิน "
                                 f"({speech_values(again)} != {want}) ไม่ใช้บทถอดเสียงนี้")
        dest = out / sid
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(eval_run / sid / "result.json", dest / "result.json")
        atomic_json(dest / "topics.json", clip.topics)
        atomic_json(dest / "transcript.json", transcript)
        print(f"{sid}: พร้อม (บทถอดเสียงจาก{source})", flush=True)
        done.append(sid)
    lines = ["# 8 คลิปประเมิน SC02 สำหรับ eval.llm_compare (สร้างโดย eval.llm_compare_prep)",
             "# เจ้าของเติมบรรทัด consent: <ไฟล์ใบยินยอมฉบับใหม่ที่ครอบคลุมผู้ให้บริการทุกค่าย> ก่อนรันจริง"]
    lines += [os.path.relpath(out / sid, clip_list.parent).replace(os.sep, "/") for sid in done]
    clip_list.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return done


def _read_rater(path: Path) -> tuple[list[dict], dict[tuple[str, str], str]]:
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    labels = {}
    for row in rows:
        key, label = (row["clip_id"].strip(), row["topic_id"].strip()), row.get("label", "").strip()
        if label not in LABELS:
            raise ValueError(f"{Path(path).name} {key[0]} {key[1]}: ป้าย '{label}' ต้องเป็น {', '.join(LABELS)}")
        labels[key] = label
    return rows, labels


def consensus(a: Path, b: Path, out: Path) -> dict:
    """Agreed labels; a disagreement is left blank and listed for the two raters to settle together."""
    rows, la = _read_rater(a)
    _, lb = _read_rater(b)
    if set(la) != set(lb):
        raise ValueError("ไฟล์ของผู้กรอกสองคนมีรายการหัวข้อไม่ตรงกัน")
    keys = sorted(la)
    report = stats.classification_report([la[k] for k in keys], [lb[k] for k in keys], list(LABELS))
    differ = [k for k in keys if la[k] != lb[k]]
    fields = list(rows[0])
    with Path(out).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            key = (row["clip_id"].strip(), row["topic_id"].strip())
            agreed = la[key] == lb[key]
            writer.writerow(row | {"label": la[key] if agreed else "",
                                   "note": "" if agreed else f"A={la[key]} B={lb[key]} คุยกันแล้วเติม"})
    return {"n": len(keys), "agree_pct": 100 * report["accuracy"], "kappa": report["kappa"],
            "disagree": [f"{c} {t}" for c, t in differ]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="เตรียมข้อมูลและเฉลยสำหรับ eval.llm_compare")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_in = sub.add_parser("inputs", help="สร้างโฟลเดอร์ข้อมูลเข้าของ 8 คลิปประเมิน")
    p_in.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="โฟลเดอร์ชุด SC02 (DEV_train_validation)")
    p_c = sub.add_parser("consensus", help="รวมเฉลย C2 ของผู้กรอก 2 คน")
    p_c.add_argument("rater_a", type=Path)
    p_c.add_argument("rater_b", type=Path)
    p_c.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "inputs":
            done = prepare(args.root)
            print(f"\n{len(done)} คลิปพร้อม · รายชื่อคลิป {CLIP_LIST}")
        else:
            rep = consensus(args.rater_a, args.rater_b, args.out)
            print(f"{rep['n']} หัวข้อ · ตรงกัน {rep['agree_pct']:.1f}% · kappa {rep['kappa']:.2f}")
            if rep["disagree"]:
                print("ไม่ตรงกัน (เว้นว่างใน --out ให้สองคนคุยกันแล้วเติม): " + ", ".join(rep["disagree"]))
        return 0
    except (OSError, ValueError, KeyError) as e:
        print(f"llm_compare_prep: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
