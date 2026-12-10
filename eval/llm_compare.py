"""เทียบ LLM หลายรุ่นด้วยงานจริง 2 งานของระบบ: ตัดสินความครอบคลุม C2 และ AI Coach (D-089, D-091)

แต่ละ "ข้อ" คือโฟลเดอร์ผลหนึ่งรอบ (result.json + transcript.json + topics.json) เตรียมด้วย eval.llm_compare_prep
ใช้การ์ดและบทพูดที่มีอยู่แล้ว ไม่ประมวลผลวิดีโอใหม่ ทุกงานส่งข้อความเดียวกับที่ pipeline ส่งจริง
    C2    prompt coverage-v1 (+ requote-v1) กับหัวข้อที่ยืนยันแล้ว (topics.json) และบทถอดเสียงทั้งคลิป
          ผ่าน worker.llm.coverage.analyse() ตัวเดิม ป้ายที่นับคือป้ายหลังตัวตรวจ quote (ป้ายที่ระบบใช้ให้ระดับ)
          แล้วเทียบกับเฉลยของคน (--c2-answers: clip_id, topic_id, label = clear | brief | not_mentioned)
    Coach prompt coach-v2 + coach.speech_guidance และข้อมูลจาก coach.build_input() (ผลวัด 8 เกณฑ์ หัวข้อ
          บทพูดเฉพาะช่วงหลักฐาน) ผ่าน/ไม่ผ่านด้วยตัวตรวจเดิม coach.verify()
ไม่ส่งวิดีโอ ไม่มีตัวตรวจใหม่

กฎตัดสิน (D-091 เขียนไว้ก่อนรันจริง 10 ธ.ค. 2569 แทนกฎเดิมของ D-089 ห้ามแก้หลังเห็นผล)
    0. นับเฉพาะรุ่นที่รันครบทุกคลิปทุกรอบทั้งสองงาน ถ้ารันไม่ครบ (หยุดเพราะงบหรือผิดพลาด) ยังตัดสินไม่ได้
    1. ตัวชี้วัดหลัก = ความตรงของ C2: สัดส่วนหัวข้อที่ป้ายของรุ่นตรงกับเฉลยของคน เฉลี่ยทุกรอบ (--repeats)
       รายงาน macro-F1 และ kappa ประกอบ
    2. รุ่นที่ดีที่สุด = ความตรง C2 สูงสุด (เท่ากันให้ดูข้อที่ผ่านตัวตรวจของโค้ช)
    3. ช่วงความเชื่อมั่นร้อยละ 95 ของผลต่างความตรง C2 แบบจับคู่ (bootstrap สุ่มคลิปซ้ำ 2,000 รอบ seed 2026)
       รุ่นที่ช่วงของผลต่างกับรุ่นที่ดีที่สุดคร่อม 0 ถือว่า "แยกไม่ออก" และเป็นตัวเลือกด้วย
    4. ตัดตัวเลือกที่ผ่านตัวตรวจของโค้ชน้อยกว่าตัวเลือกที่ผ่านมากที่สุดเกิน 2 ข้อ
    5. ในตัวเลือกที่เหลือ เลือกรุ่นที่ค่าใช้จ่ายต่อรอบวิเคราะห์ (C2 + โค้ช) ต่ำที่สุด
       ถ้ารุ่นถัดไปแพงกว่าไม่เกินร้อยละ 20 ถือว่าราคาใกล้กัน ให้เลือกรุ่นที่เวลากลางต่อรอบสั้นกว่า
    6. ค่าใช้จ่ายต่อรอบ x 200 รอบต่อเดือน (--rounds-per-month) ต้องไม่เกินงบ 10 USD ต่อเดือน
       ถ้าเกิน รายงานว่า "เกินงบ" และให้เจ้าของตัดสินว่าจะเพิ่มงบหรือใช้รุ่นถัดไปที่อยู่ในงบ
    ชุดทดสอบเล็ก (8 คลิป x 4 หัวข้อ) ช่วงความเชื่อมั่นจะกว้าง ผล "แยกไม่ออก" แล้วได้รุ่นที่ถูกกว่าเป็นผลที่ใช้ได้
    อัตรา JSON ที่ใช้ได้และเวลาเป็นข้อมูลประกอบ การเปลี่ยนรุ่นบนระบบจริงเป็นมติแยกของเจ้าของ

ความยินยอม (ต้องมีก่อนส่งข้อมูลใดขึ้นคลาวด์)
    --clip-list คือไฟล์รายชื่อโฟลเดอร์ผลที่เจ้าของบันทึกว่าส่งบทถอดเสียงและหัวข้อให้ LLM บนคลาวด์ได้
    บรรทัดละหนึ่งโฟลเดอร์ (เส้นทางเทียบกับตำแหน่งไฟล์รายชื่อ หรือเส้นทางเต็ม) บรรทัดว่างและ # ข้ามได้
    บรรทัด `consent: <มติหรือไฟล์ใบยินยอม>` จำเป็นสำหรับการรันจริง (--allow-openrouter)
    ใบยินยอมต้องครอบคลุมผู้ให้บริการทุกค่ายใน --models (เช่น OpenAI, Anthropic ไม่ใช่เฉพาะ Google)
    สคริปต์พิมพ์รายชื่อคลิปทุกครั้ง และไม่รับคลิปที่ไม่อยู่ในไฟล์ (--only ใช้เลือกบางคลิปจากไฟล์เท่านั้น)

งบ
    งบรวมทุกครั้งที่รัน ไม่เกิน 10 USD (MAX_BUDGET_USD) นับรวมค่าใช้จ่ายของทุกโฟลเดอร์ใน data/eval/llm_compare/
    --dry-run ประเมินค่าใช้จ่ายจากจำนวนตัวอักษร (ประมาณเป็น token แบบเผื่อไว้) และราคาของ OpenRouter ไม่ส่งข้อมูลใด
    รันจริงไม่เริ่มถ้าค่าประเมินเกินงบที่เหลือ และก่อนทุกคำขอจะตรวจว่า ค่าที่ใช้แล้ว + เพดานของคำขอนั้น
    (token ขาเข้าประเมิน + llm.max_tokens เต็ม) ไม่เกินงบ ไม่เช่นนั้นหยุดทันที (status budget_stop)
    ค่าใช้จ่ายจริงคิดจาก usage ที่ OpenRouter ตอบกลับ x ราคาต่อ token ของรุ่นนั้น

รุ่น
    เลือกรุ่นต่อรอบผ่าน OPENROUTER_MODEL แล้วอ่านด้วย llm_settings() เหมือนระบบจริง (ไม่แตะ eval/run_sc02.py)
    แผน 5 รุ่น: Flash-Lite (ตัวเดิม), รุ่นกลางของ Google (Gemini 2.5 Flash ไม่มีผู้ให้บริการบน OpenRouter
    ตั้งแต่ 1 ธ.ค. 2569 เจ้าของเลือกตัวแทน) และรุ่นบนสุดของ Google, OpenAI, Anthropic ที่คัดจาก
    กระดานผลสาธารณะ (Knowledge/02_Research/LLM_LEADERBOARDS.md) ใส่ใน --models หลังตรวจชื่อและราคาบน OpenRouter
    ชื่อรุ่นต้องผ่าน llm_client.check_model() (vendor/name ที่ล็อกรุ่นแน่นอน)
    รุ่นที่ "คิดก่อนตอบ" อาจใช้ token ขาออกเกิน llm.max_tokens จนตอบไม่ครบ ผลนั้นนับเป็นผลจริงของค่าตั้งระบบ

ผล: data/eval/llm_compare/<run-id>/results.json (เขียนทุกคำขอ) และ report.md (ตาราง + ผลตามกฎตัดสิน)

ตัวอย่าง (รันจากโฟลเดอร์ Code/promptpres)
    python -m eval.llm_compare --clip-list data/eval/inputs/llm_compare_clips.txt --dry-run \
        --models google/gemini-2.5-flash-lite <google-mid> <google-top> <openai-top> <anthropic-top>
    python -m eval.llm_compare --clip-list data/eval/inputs/llm_compare_clips.txt --allow-openrouter \
        --c2-answers data/eval/inputs/gt_topics_eval8.csv --models <5 รุ่นเดิม>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import statistics
import sys
import time
import urllib.request
from collections import Counter
from collections.abc import Callable
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from eval import stats
from promptpres_shared import llm_client as client
from promptpres_shared.json_files import atomic_json, read_json
from promptpres_shared.settings import (
    REPO,
    llm_enabled,
    llm_settings,
    load_thresholds,
    pipeline_config,
)
from worker.llm import coach, coverage

CURRENT_MODEL = "google/gemini-2.5-flash-lite"           # D-037, the model the system uses now
DEFAULT_MODELS = (CURRENT_MODEL,)    # google/gemini-2.5-flash: no OpenRouter provider since 1 Dec 2026
MAX_BUDGET_USD = 10.0                                    # D-091: owner said cost is not a concern, cap 10 USD
COACH_MARGIN = 2                                         # rule 4: "more than 2 items fewer"
NEAR_PRICE = 0.20                                        # rule 5: "not more than 20 % dearer" = close in price
ROUNDS_PER_MONTH = 200                                   # rule 6
BOOT_REPS, BOOT_SEED = 2000, 2026                        # rule 3
MONTHLY_BUDGET_USD = 10.0
C2_LABELS = coverage.LABELS
OUT_ROOT = REPO / "data" / "eval" / "llm_compare"
MODELS_URL = "https://openrouter.ai/api/v1/models"       # public price list: GET, no key, no clip data
CHARS_PER_TOKEN = 1.2      # conservative; coach-v1 runs on Gemini measured ~2.65 Thai-heavy chars per token
COMPLETION_TOKENS = 1500   # estimate per request; coach replies on flash-lite were 316-552 tokens


class CompareError(ValueError):
    """Input, consent or budget problem; the message is shown to the user."""


# --------------------------------------------------------------------------- clip list (consent gate)
@dataclass(frozen=True)
class ClipList:
    path: Path
    sha256: str
    consent: str | None
    folders: dict[str, Path]          # clip id (folder name) -> result folder, in file order


def read_clip_list(path: Path) -> ClipList:
    path = Path(path)
    raw = path.read_bytes()
    consent, folders = None, {}
    for n, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("consent:"):
            consent = line.split(":", 1)[1].strip() or None
            continue
        folder = Path(line)
        folder = (folder if folder.is_absolute() else path.parent / folder).resolve()
        if folder.name in folders:
            raise CompareError(f"{path.name} บรรทัด {n}: คลิป {folder.name} ซ้ำ")
        folders[folder.name] = folder
    if not folders:
        raise CompareError(f"{path.name}: ไม่มีรายชื่อโฟลเดอร์ผล")
    return ClipList(path, hashlib.sha256(raw).hexdigest(), consent, folders)


def select_clips(clips: ClipList, only: list[str] | None) -> list[str]:
    """Clip ids to run, in list order. Anything asked for that the list does not name is refused."""
    if not only:
        return list(clips.folders)
    names = [Path(o).name for o in only]
    refused = [n for n in names if n not in clips.folders]
    if refused:
        raise CompareError("คลิปไม่อยู่ในรายชื่อที่ได้รับอนุญาต: " + ", ".join(refused))
    return [cid for cid in clips.folders if cid in set(names)]


# --------------------------------------------------------------------------- one item = one result folder
@dataclass(frozen=True)
class Item:
    clip_id: str
    criteria: list
    duration_s: float
    system: str
    user: str


def coach_spec() -> dict:
    return pipeline_config()["coach"]


def system_prompt(spec: dict) -> tuple[str, str]:
    """(system text, recorded revision) exactly as coach.generate() builds them."""
    system, version = client.load_prompt(coach.PROMPT)
    if speech_guidance := spec.get("speech_guidance"):
        system += "\n\n" + speech_guidance
    return system, spec.get("prompt_revision", version)


def load_item(clip_id: str, folder: Path, spec: dict, system: str) -> Item:
    try:
        result = read_json(folder / "result.json")
        transcript = read_json(folder / "transcript.json")
    except (OSError, ValueError) as e:
        raise CompareError(f"{clip_id}: อ่าน result.json / transcript.json ไม่ได้ ({type(e).__name__})") from None
    topics = result.get("topics")
    if not topics and (folder / "topics.json").is_file():
        topics = read_json(folder / "topics.json")    # pipeline: result topics, else the confirmed plan
    duration = result.get("duration_s")
    if result.get("status") != "done" or not duration or not any(c["status"] == "ok" for c in result["criteria"]):
        raise CompareError(f"{clip_id}: ผลยังไม่เสร็จหรือไม่มีเกณฑ์ที่วิเคราะห์ได้")
    payload = coach.build_input(result["criteria"], topics or [], duration, result.get("target_duration_s"),
                                spec, transcript)
    user = "RESULT\n" + json.dumps(payload, ensure_ascii=False)
    return Item(clip_id, result["criteria"], float(duration), system, user)


@dataclass(frozen=True)
class C2Item:
    clip_id: str
    topics: list          # confirmed topics only: id, title, order, key_point (no earlier coverage answer)
    transcript: dict
    duration_s: float


def load_c2_item(clip_id: str, folder: Path) -> C2Item:
    """The input C2 gets in the pipeline: the confirmed topic list (topics.json), never result.json topics,
    which already hold the current model's coverage answers."""
    try:
        topics = read_json(folder / "topics.json")
        transcript = read_json(folder / "transcript.json")
        duration = read_json(folder / "result.json").get("duration_s")
    except (OSError, ValueError) as e:
        raise CompareError(f"{clip_id}: อ่าน topics.json / transcript.json / result.json ไม่ได้ ({type(e).__name__})") from None
    if not isinstance(topics, list) or not topics or not (transcript or {}).get("words") or not duration:
        raise CompareError(f"{clip_id}: ไม่มีหัวข้อที่ยืนยัน บทถอดเสียง หรือความยาวคลิป")
    keep = ("id", "title", "order", "key_point")
    return C2Item(clip_id, [{k: t[k] for k in keep if k in t} for t in topics], transcript, float(duration))


def c2_prompt_text(item: C2Item, llm_cfg: dict) -> str:
    """System + user text of the first C2 request (for the cost estimate and the budget ceiling)."""
    system, _ = client.load_prompt(coverage.PROMPT)
    lines = coverage.transcript_lines(item.transcript["words"], llm_cfg["transcript_line_gap_s"],
                                      llm_cfg["transcript_line_max_s"])
    return system + coverage.prompt_input(item.topics, lines)


def read_answers(path: Path, clip_ids: list[str]) -> dict[tuple[str, str], str]:
    """Human C2 answers {(clip_id, topic_id): label}; every selected clip must have every row labelled."""
    import csv
    answers, blank = {}, []
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            clip, tid, label = (row.get(k, "").strip() for k in ("clip_id", "topic_id", "label"))
            if clip not in clip_ids:
                continue
            if not label:
                blank.append(f"{clip} {tid}")
                continue
            if label not in C2_LABELS:
                raise CompareError(f"เฉลย C2 {clip} {tid}: ป้าย '{label}' ต้องเป็น {', '.join(C2_LABELS)}")
            if (clip, tid) in answers:
                raise CompareError(f"เฉลย C2 {clip} {tid} ซ้ำ")
            answers[(clip, tid)] = label
    missing = [c for c in clip_ids if not any(k[0] == c for k in answers)]
    if blank or missing:
        raise CompareError("เฉลย C2 ยังไม่ครบ: " + ", ".join(blank + [f"{c} (ไม่มีแถว)" for c in missing]))
    return answers


# --------------------------------------------------------------------------- prices and cost
def load_prices(path: Path | None, models: list[str]) -> dict[str, tuple[float, float]]:
    """{model: (USD per prompt token, USD per completion token)}.

    The file may be OpenRouter's /api/v1/models reply ({"data": [{"id", "pricing": {...}}]}) or a plain
    {model: {"prompt": x, "completion": y}}. Without a file the public list is downloaded (no key, no clip data).
    """
    if path is None:
        with urllib.request.urlopen(MODELS_URL, timeout=30) as reply:
            doc = json.load(reply)
    else:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    table = {m["id"]: m.get("pricing", {}) for m in doc["data"]} if "data" in doc else doc
    prices = {}
    for model in models:
        p = table.get(model)
        if p is None:
            raise CompareError(f"ไม่พบราคาของ {model} ในรายการราคา (ตรวจชื่อรุ่นบน OpenRouter)")
        prices[model] = (float(p["prompt"]), float(p["completion"]))
    return prices


def tokens_estimate(text: str, chars_per_token: float) -> int:
    return math.ceil(len(text) / chars_per_token)


def cost(prices: tuple[float, float], prompt_tokens: int | None, completion_tokens: int | None) -> float:
    return (prompt_tokens or 0) * prices[0] + (completion_tokens or 0) * prices[1]


def estimate(items: list[Item], models: list[str], repeats: int, prices: dict, chars_per_token: float,
             completion_tokens: int) -> dict[str, float]:
    """Estimated USD per model for all repeats (one request per item; a non-JSON retry is not included)."""
    prompt = sum(tokens_estimate(i.system + i.user, chars_per_token) for i in items)
    return {m: repeats * (prompt * prices[m][0] + len(items) * completion_tokens * prices[m][1]) for m in models}


def spent_before(out_root: Path) -> float:
    """USD already spent by earlier runs (every results.json under out_root)."""
    total = 0.0
    for path in sorted(Path(out_root).glob("*/results.json")):
        total += float(read_json(path).get("spent_usd") or 0)
    return total


# --------------------------------------------------------------------------- calling the model
Sender = Callable[[dict, str, list], dict]     # (llm cfg, model, messages) -> {text, prompt_tokens, ...}


def openrouter_sender(cfg: dict, model: str, messages: list) -> dict:
    """One real request through the same client and retry rules as production (llm_client)."""
    sdk = client._client(cfg)
    with (sdk if hasattr(sdk, "__enter__") else nullcontext(sdk)):
        reply = client._ask(sdk, cfg, model, messages, "coach", None)
    choice = reply.choices[0] if reply.choices else None
    usage = getattr(reply, "usage", None)
    return {"text": (choice.message.content if choice and choice.message else "") or "",
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            "response_model": getattr(reply, "model", None)}


@contextmanager
def model_env(model: str):
    """Pick the model the way the system does: OPENROUTER_MODEL, read back by llm_settings()."""
    old = os.environ.get("OPENROUTER_MODEL")
    os.environ["OPENROUTER_MODEL"] = model
    try:
        cfg = llm_settings()
        if cfg["model"] != model:
            raise CompareError(f"llm_settings() ไม่ได้ใช้ {model}")
        client.check_model(cfg["model"])
        yield cfg
    finally:
        if old is None:
            os.environ.pop("OPENROUTER_MODEL", None)
        else:
            os.environ["OPENROUTER_MODEL"] = old


REASONS = (("วลีต้องห้าม", "banned_phrase"), ("ไม่ได้อ้างเวลา", "missing_time"),
           ("นอกรูปแบบ", "bare_time"), ("นอกความยาวคลิป", "wrong_time"), ("ไม่ตรงกับหลักฐาน", "wrong_time"),
           ("อย่างน้อย", "too_few_items"), ("ยาวเกิน", "text_length"), ("รหัสเกณฑ์", "wrong_criterion"),
           ("วิเคราะห์ได้", "wrong_criterion"), ("ระดับ 3-4", "wrong_criterion"), ("ไม่ใช่", "not_object"))


def reason_kind(message: str) -> str:
    return next((kind for text, kind in REASONS if text in message), "other")


class BudgetStop(Exception):
    pass


class Budget:
    def __init__(self, limit: float, spent: float):
        self.limit, self.spent = limit, spent

    def reserve(self, ceiling: float) -> None:
        if self.spent + ceiling > self.limit + 1e-12:
            raise BudgetStop(f"ใช้ไป {self.spent:.4f} USD + เพดานคำขอถัดไป {ceiling:.4f} USD เกินงบ {self.limit:.2f} USD")


def run_item(item: Item, cfg: dict, model: str, price: tuple[float, float], spec: dict, budget: Budget,
             sender: Sender, chars_per_token: float) -> dict:
    """Ask like chat_json (one more request when the reply is not JSON), then coach.verify()."""
    messages = [{"role": "system", "content": item.system}, {"role": "user", "content": item.user}]
    ceiling = cost(price, tokens_estimate(item.system + item.user, chars_per_token), int(cfg["max_tokens"]))
    requests, answer = [], None
    for _attempt in range(2):
        budget.reserve(ceiling)
        started = time.perf_counter()
        try:
            reply = sender(cfg, model, messages)
        except client.LLMError as e:
            requests.append({"error": str(e), "latency_s": round(time.perf_counter() - started, 2),
                             "json_ok": False, "cost_usd": 0.0})
            return {"passed": False, "reason": str(e), "reason_kind": "llm_error", "requests": requests}
        latency = time.perf_counter() - started
        spent = cost(price, reply.get("prompt_tokens"), reply.get("completion_tokens"))
        budget.spent += spent
        try:
            answer = client.parse_json(reply["text"])
        except ValueError:
            answer = None
        requests.append({"json_ok": answer is not None, "prompt_tokens": reply.get("prompt_tokens"),
                         "completion_tokens": reply.get("completion_tokens"), "cost_usd": round(spent, 6),
                         "latency_s": round(latency, 2), "response_model": reply.get("response_model")})
        if answer is not None:
            break
    if answer is None:
        return {"passed": False, "reason": "ตอบไม่เป็น JSON 2 ครั้ง", "reason_kind": "json_invalid",
                "requests": requests}
    try:
        items, hidden = coach.verify(answer, item.criteria, item.duration_s, spec)
    except coach.CoachRejected as e:
        return {"passed": False, "reason": str(e), "reason_kind": reason_kind(str(e)), "requests": requests,
                "raw": answer}
    return {"passed": True, "reason": None, "reason_kind": None, "requests": requests, "raw": answer,
            "items": len(items), "hidden": hidden}


@contextmanager
def chat_through(sender: Sender, cfg: dict, model: str, price: tuple[float, float], budget: Budget,
                 requests: list, chars_per_token: float):
    """Route llm_client.chat_json (what coverage.analyse calls) through `sender` with the same budget check,
    cost and latency record as the coach task. Same rule as chat_json: one more request when not JSON."""
    real = client.chat_json

    def chat_json(system: str, user: str, *, purpose: str, **_kw) -> tuple[dict, dict]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        ceiling = cost(price, tokens_estimate(system + user, chars_per_token), int(cfg["max_tokens"]))
        for _attempt in range(2):
            budget.reserve(ceiling)
            started = time.perf_counter()
            reply = sender(cfg, model, messages)            # LLMError goes up to run_c2_item
            latency = time.perf_counter() - started
            spent = cost(price, reply.get("prompt_tokens"), reply.get("completion_tokens"))
            budget.spent += spent
            try:
                data = client.parse_json(reply["text"])
            except ValueError:
                data = None
            requests.append({"purpose": purpose, "json_ok": data is not None,
                             "prompt_tokens": reply.get("prompt_tokens"),
                             "completion_tokens": reply.get("completion_tokens"), "cost_usd": round(spent, 6),
                             "latency_s": round(latency, 2), "response_model": reply.get("response_model")})
            if data is not None:
                return data, {"model": model, "response_model": reply.get("response_model"), "purpose": purpose,
                              "prompt_tokens": reply.get("prompt_tokens"),
                              "completion_tokens": reply.get("completion_tokens")}
        raise client.LLMError(f"แบบจำลองภาษาตอบไม่เป็น JSON 2 ครั้ง ({purpose})")

    client.chat_json = chat_json
    try:
        yield
    finally:
        client.chat_json = real


def run_c2_item(item: C2Item, cfg: dict, model: str, price: tuple[float, float], llm_cfg: dict, c2_spec: dict,
                budget: Budget, sender: Sender, chars_per_token: float) -> dict:
    """coverage.analyse() exactly as the pipeline calls it (no cache file) -> the verified label per topic."""
    requests: list = []
    try:
        with chat_through(sender, cfg, model, price, budget, requests, chars_per_token):
            out = coverage.analyse(item.topics, item.transcript, item.duration_s, None, llm_cfg, c2_spec,
                                   reuse=False)
    except client.LLMError as e:
        return {"ok": False, "reason": str(e), "labels": {}, "requests": requests}
    return {"ok": True, "reason": None, "requests": requests,
            "labels": {t["id"]: t["label"] for t in out["topics"]},
            "llm_labels": {t["id"]: t["llm_label"] for t in out["topics"]},
            "rejected": {t["id"]: t["rejected"] for t in out["topics"] if t["rejected"]}}


# --------------------------------------------------------------------------- summary and decision
def _round_key(c: dict) -> tuple[int, str]:
    return c["repeat"], c["clip_id"]


def summarise(calls: list[dict], models: list[str], clip_ids: list[str], repeats: int,
              answers: dict[tuple[str, str], str] | None = None) -> list[dict]:
    """One row per model: coach pass counts, C2 agreement with the human answers, cost and time per round."""
    rows = []
    for model in models:
        mine = [c for c in calls if c["model"] == model]
        coach_calls = [c for c in mine if c.get("task", "coach") == "coach"]
        c2_calls = [c for c in mine if c.get("task") == "c2"]
        per_repeat = [sum(c["passed"] for c in coach_calls if c["repeat"] == r) for r in range(1, repeats + 1)]
        complete = (len(coach_calls) == len(clip_ids) * repeats
                    and (answers is None or len(c2_calls) == len(clip_ids) * repeats))
        verdicts: dict[str, set] = {}
        for c in coach_calls:
            verdicts.setdefault(c["clip_id"], set()).add(c["passed"])
        reqs = [q for c in mine for q in c["requests"]]
        latencies = [q["latency_s"] for q in reqs if "latency_s" in q]
        cost_total = sum(q.get("cost_usd") or 0 for q in reqs)
        per_round: dict[tuple, float] = {}
        for c in mine:
            per_round[_round_key(c)] = per_round.get(_round_key(c), 0.0) + sum(
                q.get("latency_s") or 0 for q in c["requests"])
        rounds = len(clip_ids) * repeats
        reasons = Counter(c["reason_kind"] for c in coach_calls if not c["passed"])
        row = {
            "model": model, "complete": complete, "calls": len(mine),
            "passed_per_repeat": per_repeat,
            "passed_mean": statistics.fmean(per_repeat) if complete else None,
            "stable_items": sum(len(v) == 1 for v in verdicts.values()) if complete else None,
            "json_valid_rate": sum(q["json_ok"] for q in reqs) / len(reqs) if reqs else None,
            "cost_usd": round(cost_total, 6),
            "cost_per_repeat_usd": round(cost_total / repeats, 6) if complete else None,
            "cost_per_call_usd": cost_total / len(coach_calls) if coach_calls else None,
            "cost_per_round_usd": cost_total / rounds if complete else None,
            "latency_median_s": statistics.median(latencies) if latencies else None,
            "latency_max_s": max(latencies) if latencies else None,
            "round_latency_median_s": statistics.median(per_round.values()) if per_round else None,
            "fail_reasons": dict(reasons)}
        if answers is not None:
            row |= c2_summary(c2_calls, answers, repeats, complete)
        rows.append(row)
    return rows


def c2_summary(c2_calls: list[dict], answers: dict[tuple[str, str], str], repeats: int, complete: bool) -> dict:
    """Agreement with the human answers. A failed request counts as wrong for every topic of that clip."""
    by_round = {_round_key(c): c for c in c2_calls}
    scores, truth, pred = {}, [], []
    for (clip, tid), human in sorted(answers.items()):
        right = 0
        for r in range(1, repeats + 1):
            label = (by_round.get((r, clip)) or {}).get("labels", {}).get(tid)
            right += label == human
            if label is not None:
                truth.append(human)
                pred.append(label)
        scores[f"{clip}|{tid}"] = right / repeats
    rep = stats.classification_report(truth, pred, list(C2_LABELS)) if truth else None
    return {"c2_accuracy": statistics.fmean(scores.values()) if complete else None,
            "c2_scores": scores, "c2_failed": sum(not c["ok"] for c in c2_calls),
            "c2_macro_f1": None if rep is None else rep["macro_f1"],
            "c2_kappa": None if rep is None else rep["kappa"],
            "c2_stable": None if not complete else sum(
                len({(by_round.get((r, k.split("|")[0])) or {}).get("labels", {}).get(k.split("|")[1])
                     for r in range(1, repeats + 1)}) == 1 for k in scores)}


def paired_c2_interval(a: dict[str, float], b: dict[str, float], reps: int = BOOT_REPS,
                       seed: int = BOOT_SEED) -> tuple[float, float, float]:
    """(difference a - b, low, high) of C2 agreement; 95 % interval from resampling whole clips."""
    clips = sorted({k.split("|")[0] for k in a})
    per_clip = {c: [a[k] - b[k] for k in a if k.split("|")[0] == c] for c in clips}
    sums = np.array([sum(per_clip[c]) for c in clips])
    counts = np.array([len(per_clip[c]) for c in clips])
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(clips), size=(reps, len(clips)))
    diffs = sums[picks].sum(axis=1) / counts[picks].sum(axis=1)
    low, high = np.percentile(diffs, [2.5, 97.5])
    return float(sums.sum() / counts.sum()), float(low), float(high)


def decide(rows: list[dict], rounds_per_month: int = ROUNDS_PER_MONTH) -> dict:
    """Apply the decision rule written in the module docstring (D-091)."""
    if len(rows) < 2:
        return {"verdict": "undecided", "text": "ยังตัดสินไม่ได้: ต้องมีอย่างน้อย 2 รุ่น"}
    if not all(r["complete"] for r in rows):
        return {"verdict": "undecided", "text": "ยังตัดสินไม่ได้: มีรุ่นที่รันไม่ครบทุกคลิปทุกรอบ"}
    if any(r.get("c2_accuracy") is None for r in rows):
        return {"verdict": "undecided", "text": "ยังตัดสินไม่ได้: ไม่มีผล C2 เทียบเฉลยของคน (--c2-answers)"}
    best = max(rows, key=lambda r: (r["c2_accuracy"], r["passed_mean"]))                    # rule 2
    intervals = {r["model"]: paired_c2_interval(best["c2_scores"], r["c2_scores"]) for r in rows
                 if r is not best}
    tied = [best] + [r for r in rows if r is not best and intervals[r["model"]][1] <= 0]   # rule 3
    top_coach = max(r["passed_mean"] for r in tied)
    kept = [r for r in tied if top_coach - r["passed_mean"] <= COACH_MARGIN]               # rule 4
    kept.sort(key=lambda r: r["cost_per_round_usd"])
    pick = kept[0]                                                                          # rule 5
    if len(kept) > 1 and kept[1]["cost_per_round_usd"] <= pick["cost_per_round_usd"] * (1 + NEAR_PRICE):
        near = [r for r in kept if r["cost_per_round_usd"] <= pick["cost_per_round_usd"] * (1 + NEAR_PRICE)]
        pick = min(near, key=lambda r: r["round_latency_median_s"])
    monthly = pick["cost_per_round_usd"] * rounds_per_month                                # rule 6
    out = {"best_c2": best["model"], "candidates": [r["model"] for r in tied],
           "after_coach_check": [r["model"] for r in kept], "pick": pick["model"],
           "monthly_usd": monthly, "rounds_per_month": rounds_per_month,
           "intervals": {m: {"diff": d, "low": lo, "high": hi} for m, (d, lo, hi) in intervals.items()}}
    text = (f"C2 ตรงกับคนมากที่สุด: {best['model']} ({100 * best['c2_accuracy']:.1f}%) · "
            f"แยกไม่ออกจากรุ่นนี้: {', '.join(r['model'] for r in tied[1:]) or 'ไม่มี'} · "
            f"เลือก {pick['model']} ค่าใช้จ่าย {pick['cost_per_round_usd']:.4f} USD ต่อรอบ "
            f"x {rounds_per_month} รอบ = {monthly:.2f} USD ต่อเดือน")
    if monthly > MONTHLY_BUDGET_USD:
        return out | {"verdict": "over_budget",
                      "text": text + f" เกินงบ {MONTHLY_BUDGET_USD:g} USD ต่อเดือน: เจ้าของตัดสินว่าจะเพิ่มงบหรือใช้รุ่นถัดไป"}
    return out | {"verdict": "keep_current" if pick["model"] == CURRENT_MODEL else "switch",
                  "text": text + (" (รุ่นเดิม)" if pick["model"] == CURRENT_MODEL else
                                  " · การเปลี่ยนรุ่นบนระบบจริงเป็นมติแยกของเจ้าของ")}


def _pct(x):
    return None if x is None else f"{100 * x:.1f}%"


def report_md(doc: dict) -> str:
    from eval.tables import (
        md_table,
    )
    rows = []
    n = len(doc["clips"])
    for r in doc["summary"]:
        per_call = r["cost_per_call_usd"]
        rows.append({"model": r["model"], "c2": _pct(r.get("c2_accuracy")),
                     "f1": None if r.get("c2_macro_f1") is None else f"{r['c2_macro_f1']:.2f}",
                     "c2fail": r.get("c2_failed"),
                     "passed": " / ".join(f"{p}/{n}" for p in r["passed_per_repeat"]),
                     "stable": r["stable_items"], "json": _pct(r["json_valid_rate"]),
                     "round": None if r["cost_per_round_usd"] is None else f"{r['cost_per_round_usd']:.5f}",
                     "per10": None if not per_call else f"{MONTHLY_BUDGET_USD / per_call:,.0f}",
                     "lat": r["round_latency_median_s"],
                     "why": ", ".join(f"{k} {v}" for k, v in sorted(r["fail_reasons"].items())) or "-"})
    cols = [("model", "รุ่น"), ("c2", "C2 ตรงกับคน"), ("f1", "C2 macro-F1"), ("c2fail", "C2 เรียกไม่สำเร็จ"),
            ("passed", "โค้ชผ่านตัวตรวจ (ต่อรอบ)"), ("stable", "ข้อโค้ชที่ผลเท่ากันทุกรอบ"), ("json", "JSON ใช้ได้"),
            ("round", "USD ต่อรอบวิเคราะห์"), ("per10", "โค้ชกี่ครั้งต่อ 10 USD"), ("lat", "เวลากลางต่อรอบ (วินาที)"),
            ("why", "เหตุที่โค้ชไม่ผ่าน")]
    dec = doc["decision"]
    ci = [{"model": m, "diff": f"{100 * v['diff']:+.1f}", "ci": f"[{100 * v['low']:+.1f}, {100 * v['high']:+.1f}]"}
          for m, v in (dec.get("intervals") or {}).items()]
    lines = [f"# เทียบ LLM ด้วยงาน C2 และ AI Coach · {doc['run_id']}", "",
             (f"prompt {doc['prompt_revision']} + {coverage.PROMPT} · {n} คลิป · {doc['repeats']} รอบ · "
              f"temperature {doc['llm']['temperature']} · สถานะ {doc['status']} · ใช้ไป {doc['spent_usd']:.4f} USD"), "",
             md_table(rows, cols), ""]
    if ci:
        lines += [(f"ผลต่างความตรง C2 ของ {dec['best_c2']} ลบรุ่นอื่น (จุดร้อยละ, ช่วงความเชื่อมั่นร้อยละ 95 "
                   f"จากการสุ่มคลิปซ้ำ {BOOT_REPS} รอบ)"), "",
                  md_table(ci, [("model", "รุ่น"), ("diff", "ผลต่าง"), ("ci", "ช่วง 95%")]), ""]
    lines += ["## ผลตามกฎตัดสิน (เขียนไว้ก่อนรัน D-091)", "", dec["text"], "",
              (f"ความยินยอม: {doc['clip_list']['consent']} · รายชื่อคลิป `{doc['clip_list']['path']}` "
               f"(sha256 {doc['clip_list']['sha256'][:12]})"), "", "คลิป: " + ", ".join(doc["clips"])]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- run
@dataclass(frozen=True)
class C2Task:
    items: list[C2Item]                       # same clips and order as the coach items
    answers: dict[tuple[str, str], str] | None
    llm_cfg: dict                             # pipeline-v0.yaml llm (transcript line settings)
    spec: dict                                # thresholds criteria.C2


def run(items: list[Item], models: list[str], repeats: int, prices: dict, budget: Budget, out_dir: Path,
        header: dict, spec: dict, sender: Sender = openrouter_sender,
        chars_per_token: float = CHARS_PER_TOKEN, c2: C2Task | None = None,
        rounds_per_month: int = ROUNDS_PER_MONTH) -> dict:
    out_dir.mkdir(parents=True, exist_ok=False)
    spent_at_start = budget.spent
    doc = header | {"status": "running", "spent_usd": 0.0, "calls": []}

    def save() -> None:
        doc["spent_usd"] = round(budget.spent - spent_at_start, 6)
        atomic_json(out_dir / "results.json", doc)

    save()
    try:
        for repeat in range(1, repeats + 1):
            for model in models:
                with model_env(model) as cfg:
                    for k, item in enumerate(items):
                        key = {"repeat": repeat, "model": model, "clip_id": item.clip_id}
                        if c2 is not None:
                            got = run_c2_item(c2.items[k], cfg, model, prices[model], c2.llm_cfg, c2.spec,
                                              budget, sender, chars_per_token)
                            doc["calls"].append(key | {"task": "c2"} | got)
                            save()
                        out = run_item(item, cfg, model, prices[model], spec, budget, sender, chars_per_token)
                        doc["calls"].append(key | {"task": "coach"} | out)
                        save()
                        c2_note = "" if c2 is None else (" · C2 " + ("ได้ป้าย" if got["ok"] else "เรียกไม่สำเร็จ"))
                        print(f"  รอบ {repeat} · {model} · {item.clip_id}{c2_note} · โค้ช "
                              f"{'ผ่าน' if out['passed'] else 'ไม่ผ่าน ' + str(out['reason_kind'])}", flush=True)
        doc["status"] = "done"
    except BudgetStop as e:
        doc["status"], doc["stop_reason"] = "budget_stop", str(e)
        print(f"หยุด: {e}", flush=True)
    answers = None if c2 is None else c2.answers
    doc["summary"] = summarise(doc["calls"], models, [i.clip_id for i in items], repeats, answers)
    doc["decision"] = decide(doc["summary"], rounds_per_month)
    save()
    (out_dir / "report.md").write_text(report_md(doc), encoding="utf-8")
    return doc


def main(argv: list[str] | None = None, sender: Sender = openrouter_sender) -> int:  # noqa: C901, PLR0912, PLR0915 (CLI entry: one branch per option, read top to bottom)
    parser = argparse.ArgumentParser(description="เทียบ LLM ด้วยงาน C2 และ AI Coach (ดูกฎตัดสินในหัวไฟล์)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="ประเมินค่าใช้จ่าย ไม่ส่งข้อมูลใด")
    mode.add_argument("--allow-openrouter", action="store_true",
                      help="รันจริง: ใช้เมื่อเจ้าของบันทึกความยินยอมของทุกคลิปในรายชื่อแล้ว")
    parser.add_argument("--clip-list", type=Path, required=True, help="ไฟล์รายชื่อโฟลเดอร์ผลที่อนุญาต")
    parser.add_argument("--only", nargs="+", help="เลือกบางคลิปจากรายชื่อ (คลิปนอกรายชื่อถูกปฏิเสธ)")
    parser.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS),
                        help="รุ่นที่เทียบ (แผน 5 รุ่น: ใส่รุ่นบนสุดของแต่ละค่ายเอง)")
    parser.add_argument("--c2-answers", type=Path, help="เฉลย C2 ของคน (clip_id, topic_id, label) จำเป็นตอนรันจริง")
    parser.add_argument("--rounds-per-month", type=int, default=ROUNDS_PER_MONTH,
                        help=f"ใช้ในกฎข้อ 6 (ค่าที่ประกาศไว้ {ROUNDS_PER_MONTH})")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--budget-usd", type=float, default=MAX_BUDGET_USD,
                        help=f"งบรวมทุกครั้งที่รัน ไม่เกิน {MAX_BUDGET_USD:g}")
    parser.add_argument("--prices", type=Path, help="ไฟล์ราคา (คำตอบ /api/v1/models ของ OpenRouter) ถ้าไม่ใส่จะดาวน์โหลด")
    parser.add_argument("--chars-per-token", type=float, default=CHARS_PER_TOKEN)
    parser.add_argument("--completion-tokens", type=int, default=COMPLETION_TOKENS)
    parser.add_argument("--out-root", type=Path, default=OUT_ROOT)
    args = parser.parse_args(argv)
    try:
        if not 0 < args.budget_usd <= MAX_BUDGET_USD:
            raise CompareError(f"--budget-usd ต้องมากกว่า 0 และไม่เกิน {MAX_BUDGET_USD:g}")
        if args.repeats < 1 or len(set(args.models)) != len(args.models):
            raise CompareError("--repeats ต้องอย่างน้อย 1 และรุ่นห้ามซ้ำ")
        for model in args.models:
            client.check_model(model)
        clips = read_clip_list(args.clip_list)
        clip_ids = select_clips(clips, args.only)
        print(f"รายชื่อคลิป {clips.path} · ความยินยอม: {clips.consent or '(ไม่มีบรรทัด consent:)'}")
        for n, cid in enumerate(clip_ids, 1):
            print(f"  {n:2d}. {cid}  ({clips.folders[cid]})")
        spec = coach_spec()
        system, revision = system_prompt(spec)
        items = [load_item(cid, clips.folders[cid], spec, system) for cid in clip_ids]
        c2_items = [load_c2_item(cid, clips.folders[cid]) for cid in clip_ids]
        llm_cfg = pipeline_config()["llm"]
        prices = load_prices(args.prices, args.models)
        est = estimate(items, args.models, args.repeats, prices, args.chars_per_token, args.completion_tokens)
        c2_prompt = sum(tokens_estimate(c2_prompt_text(i, llm_cfg), args.chars_per_token) for i in c2_items)
        for m in args.models:
            est[m] += args.repeats * (c2_prompt * prices[m][0]
                                      + len(c2_items) * args.completion_tokens * prices[m][1])
        before = spent_before(args.out_root)
        left = args.budget_usd - before
        print(f"\nประเมินค่าใช้จ่าย ({len(items)} คลิป x 2 งาน (C2 + โค้ช) x {args.repeats} รอบ, "
              f"{args.chars_per_token:g} ตัวอักษร/token, ขาออก {args.completion_tokens} token/ครั้ง, "
              "ไม่รวมการถาม quote ซ้ำของ C2):")
        for model in args.models:
            print(f"  {model}: {est[model]:.4f} USD  (ราคา {prices[model][0] * 1e6:g} / {prices[model][1] * 1e6:g} USD ต่อล้าน token)")
        total = sum(est.values())
        print(f"  รวม {total:.4f} USD · ใช้ไปแล้ว {before:.4f} USD · งบเหลือ {left:.4f} USD")
        if len(args.models) < 5:
            print(f"หมายเหตุ: แผน D-091 เทียบ 5 รุ่น ตอนนี้ใส่ {len(args.models)} รุ่น")
        answers = read_answers(args.c2_answers, clip_ids) if args.c2_answers else None
        if answers is not None:
            print(f"เฉลย C2: {len(answers)} หัวข้อจาก {args.c2_answers}")
        if total > left:
            raise CompareError("ค่าประเมินเกินงบที่เหลือ ลดจำนวนคลิป รุ่น หรือรอบ")
        if args.dry_run:
            print("dry-run: ไม่ได้ส่งข้อมูลใด")
            return 0
        if not clips.consent:
            raise CompareError("รันจริงต้องมีบรรทัด consent: <มติหรือไฟล์ใบยินยอม> ในไฟล์รายชื่อคลิป")
        if answers is None:
            raise CompareError("รันจริงต้องมี --c2-answers (เฉลย C2 ของคน) เพราะเป็นตัวชี้วัดหลักของกฎตัดสิน")
        if not llm_enabled():
            raise CompareError("โหมดนี้ปิดการเรียก LLM (PROMPTPRES_MODE=pilot)")
        if not llm_settings()["api_key"]:
            raise CompareError("ยังไม่ได้ตั้ง OPENROUTER_API_KEY")
        now = datetime.now().astimezone()
        run_id = now.strftime("%Y%m%d-%H%M%S")
        cfg = llm_settings()
        header = {"run_id": run_id, "started": now.isoformat(timespec="seconds"),
                  "decision_rule": __doc__.split("กฎตัดสิน", 1)[1].split("ความยินยอม", 1)[0].strip(),
                  "models": args.models, "current_model": CURRENT_MODEL, "repeats": args.repeats,
                  "clip_list": {"path": str(clips.path), "sha256": clips.sha256, "consent": clips.consent},
                  "clips": clip_ids, "prompt_file": coach.PROMPT, "prompt_revision": revision,
                  "c2_prompt": coverage.PROMPT, "c2_answers": {"path": str(args.c2_answers), "rows": len(answers)},
                  "rounds_per_month": args.rounds_per_month,
                  "system_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest(),
                  "llm": {k: cfg[k] for k in ("base_url", "temperature", "max_tokens", "timeout_s", "max_retries")},
                  "prices_usd_per_token": {m: list(p) for m, p in prices.items()},
                  "budget_usd": args.budget_usd, "spent_before_usd": round(before, 6), "estimate_usd": est}
        out_dir = args.out_root / run_id
        c2 = C2Task(c2_items, answers, llm_cfg, load_thresholds()["criteria"]["C2"])
        doc = run(items, args.models, args.repeats, prices, Budget(args.budget_usd, before), out_dir, header,
                  spec, sender, args.chars_per_token, c2, args.rounds_per_month)
        print(f"\n{doc['decision']['text']}\n{out_dir}")
        return 0 if doc["status"] == "done" else 2
    except (CompareError, client.LLMError, OSError) as e:
        print(f"llm_compare: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
