"""eval.llm_compare: consent gate, same input as the coach and C2, budget stop, decision rule. No network."""
import json
import shutil

import pytest

from eval import llm_compare as lc
from eval.tables import CONFIG
from promptpres_shared import llm_client
from promptpres_shared.json_files import read_json
from worker.llm import coach

MOCK = CONFIG.parent / "contracts" / "mocks" / "result_ok.json"
CURRENT, OTHER = lc.CURRENT_MODEL, "vendor-x/model-y"   # OTHER is a test id, never sent anywhere
PASS = {"strengths": [{"code": "C1", "text": "ลำดับหัวข้อใกล้กับแผนที่ยืนยันไว้"}],
        "focus": [{"code": "N1", "text": "ช่วง [1:00] มือนิ่งนาน ลองใช้มือประกอบประเด็นสำคัญ"}],
        "plan": [{"code": None, "text": "ซ้อมอีกครั้งโดยตั้งใจใช้มือประกอบตอนเปิดประเด็นใหม่"}]}
NO_TIME = PASS | {"focus": [{"code": "N1", "text": "มือนิ่งนาน ลองใช้มือประกอบประเด็นสำคัญ"}]}


def reply(answer, prompt_tokens=3000, completion_tokens=400):
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    return {"text": text, "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
            "response_model": "stub"}


def make_run(root, name):
    folder = root / "runs" / name
    folder.mkdir(parents=True)
    shutil.copy(MOCK, folder / "result.json")
    words = [{"word": "สวัสดี", "start_s": float(t), "end_s": float(t) + 0.5} for t in range(0, 640, 5)]
    (folder / "transcript.json").write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
    topics = [{"id": t["id"], "title": t["title"], "order": t["order"], "key_point": f"ใจความ {t['id']}"}
              for t in read_json(MOCK)["topics"]]
    (folder / "topics.json").write_text(json.dumps(topics, ensure_ascii=False), encoding="utf-8")
    return folder


QUOTE = "สวัสดีสวัสดีสวัสดี"           # three transcript words joined: a quote the verifier finds
C2_ANSWER = {"topics": [{"id": "t1", "label": "clear", "evidence_quote": QUOTE, "line_id": "L001", "start_s": 0},
                        {"id": "t2", "label": "brief", "evidence_quote": QUOTE, "line_id": "L001", "start_s": 0},
                        {"id": "t3", "label": "not_mentioned"}, {"id": "t4", "label": "not_mentioned"},
                        {"id": "t5", "label": "clear", "evidence_quote": "ข้อความที่ไม่มีในบทพูดเลย",
                         "line_id": "L001", "start_s": 0}]}
# after the quote check t5 becomes not_mentioned: verified labels t1 clear, t2 brief, t3-t5 not_mentioned


def write_answers(root, clips=("clip_a", "clip_b"), t1="clear"):
    path = root / "answers.csv"
    rows = ["clip_id,topic_id,topic_title,key_point,label,note"]
    for c in clips:
        rows += [f"{c},t1,,,{t1},", f"{c},t2,,,brief,", f"{c},t3,,,not_mentioned,",
                 f"{c},t4,,,not_mentioned,", f"{c},t5,,,not_mentioned,"]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def is_c2(messages):
    return messages[1]["content"].startswith("TOPICS")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("PROMPTPRES_MODE", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-real")
    for name in ("clip_a", "clip_b", "clip_c"):
        make_run(tmp_path, name)
    clip_list = tmp_path / "clips.txt"
    clip_list.write_text("# test list\nconsent: TEST-ONLY\nruns/clip_a\nruns/clip_b\n", encoding="utf-8")
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps({"data": [
        {"id": CURRENT, "pricing": {"prompt": "0.0000001", "completion": "0.0000004"}},
        {"id": OTHER, "pricing": {"prompt": "0.0000003", "completion": "0.0000025"}}]}), encoding="utf-8")
    return tmp_path, clip_list, prices


def never(*_args):
    raise AssertionError("must not send anything")


def args(clip_list, prices, out, *extra):
    return ["--clip-list", str(clip_list), "--prices", str(prices), "--out-root", str(out),
            "--models", CURRENT, OTHER, *extra]


def test_docstring_holds_decision_rule_before_any_run():
    doc = lc.__doc__
    rule = doc.split("กฎตัดสิน", 1)[1].split("ความยินยอม", 1)[0]
    for text in ("D-091", "ความตรงของ C2", "2,000 รอบ seed 2026", "คร่อม 0", "เกิน 2 ข้อ", "ร้อยละ 20",
                 "200 รอบต่อเดือน", "10 USD ต่อเดือน"):
        assert text in rule
    assert lc.CURRENT_MODEL == "google/gemini-2.5-flash-lite" and lc.MAX_BUDGET_USD == 10.0
    assert (lc.COACH_MARGIN, lc.NEAR_PRICE, lc.ROUNDS_PER_MONTH, lc.BOOT_REPS, lc.BOOT_SEED) == (2, 0.2, 200, 2000, 2026)


def test_clip_list_refuses_clips_not_on_it(setup):
    root, clip_list, _ = setup
    clips = lc.read_clip_list(clip_list)
    assert clips.consent == "TEST-ONLY" and list(clips.folders) == ["clip_a", "clip_b"]
    assert clips.folders["clip_a"] == (root / "runs" / "clip_a").resolve()
    assert lc.select_clips(clips, None) == ["clip_a", "clip_b"]
    assert lc.select_clips(clips, ["clip_b"]) == ["clip_b"]
    with pytest.raises(lc.CompareError, match="clip_c"):
        lc.select_clips(clips, ["clip_a", "clip_c"])
    clip_list.write_text("runs/clip_a\nruns/clip_a\n", encoding="utf-8")
    with pytest.raises(lc.CompareError, match="ซ้ำ"):
        lc.read_clip_list(clip_list)


def test_input_is_exactly_what_the_coach_sends(setup, monkeypatch):
    root, _, _ = setup
    seen = {}

    def capture(system, user, **_kw):
        seen.update(system=system, user=user)
        raise llm_client.LLMError("stop")

    monkeypatch.setattr(llm_client, "chat_json", capture)
    spec = lc.coach_spec()
    result = read_json(root / "runs" / "clip_a" / "result.json")
    transcript = read_json(root / "runs" / "clip_a" / "transcript.json")
    with pytest.raises(llm_client.LLMError):
        coach.generate(result["criteria"], result["topics"], result["duration_s"], result["target_duration_s"],
                       None, spec, reuse=False, transcript=transcript)
    system, revision = lc.system_prompt(spec)
    item = lc.load_item("clip_a", root / "runs" / "clip_a", spec, system)
    assert (item.system, item.user) == (seen["system"], seen["user"])
    assert coach.PROMPT == "coach-v2" and revision == spec["prompt_revision"]


def test_model_comes_from_openrouter_model_and_is_restored(monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemini-2.5-flash-lite")
    with lc.model_env(OTHER) as cfg:
        assert cfg["model"] == OTHER and lc.llm_settings()["model"] == OTHER
    assert lc.llm_settings()["model"] == "google/gemini-2.5-flash-lite"
    with pytest.raises(llm_client.LLMError), lc.model_env("vendor/model:free"):
        pass


def test_dry_run_prints_list_and_cost_and_sends_nothing(setup, capsys):
    root, clip_list, prices = setup
    out = root / "out"
    assert lc.main(args(clip_list, prices, out, "--dry-run"), sender=never) == 0
    text = capsys.readouterr().out
    assert "clip_a" in text and "clip_b" in text and "clip_c" not in text
    assert "dry-run" in text and CURRENT in text and OTHER in text
    assert not out.exists()


def test_cli_refuses_budget_over_cap_unlisted_clip_and_live_without_consent(setup, capsys):
    root, clip_list, prices = setup
    out = root / "out"
    assert lc.main(args(clip_list, prices, out, "--dry-run", "--budget-usd", "10.5"), sender=never) == 1
    assert lc.main(args(clip_list, prices, out, "--dry-run", "--only", "clip_c"), sender=never) == 1
    answers = write_answers(root)
    assert lc.main(args(clip_list, prices, out, "--allow-openrouter"), sender=never) == 1
    assert "--c2-answers" in capsys.readouterr().err
    clip_list.write_text("runs/clip_a\n", encoding="utf-8")
    assert lc.main(args(clip_list, prices, out, "--allow-openrouter", "--c2-answers", str(answers)), sender=never) == 1
    assert "consent" in capsys.readouterr().err
    assert not out.exists()


def test_estimate_over_budget_is_refused(setup, capsys):
    root, clip_list, prices = setup
    assert lc.main(args(clip_list, prices, root / "out", "--dry-run", "--budget-usd", "0.0001"), sender=never) == 1
    assert "เกินงบ" in capsys.readouterr().err


def test_live_run_with_stub_records_pass_json_cost_latency(setup):
    root, clip_list, prices = setup
    replies = {CURRENT: [reply(PASS)], OTHER: [reply("not json"), reply(NO_TIME)]}
    calls = []

    def stub(cfg, model, messages):
        assert cfg["model"] == model and cfg["temperature"] == 0
        if is_c2(messages):
            return reply(C2_ANSWER, 5000, 300) if "requote" not in messages[0]["content"] else reply({"topics": []})
        assert messages[0]["role"] == "system" and messages[1]["content"].startswith("RESULT\n")
        calls.append(model)
        queue = replies[model]
        return queue.pop(0) if len(queue) > 1 else queue[0]

    out = root / "out"
    answers = write_answers(root)
    assert lc.main(args(clip_list, prices, out, "--allow-openrouter", "--c2-answers", str(answers)), sender=stub) == 0
    (run_dir,) = out.iterdir()
    doc = read_json(run_dir / "results.json")
    assert doc["status"] == "done" and doc["clips"] == ["clip_a", "clip_b"]
    assert doc["clip_list"]["consent"] == "TEST-ONLY" and doc["prompt_revision"] == lc.coach_spec()["prompt_revision"]
    coach_calls = [c for c in doc["calls"] if c["task"] == "coach"]
    assert len(coach_calls) == 2 * 2 * 2 and calls.count(CURRENT) == 4 and calls.count(OTHER) == 5
    c2_calls = [c for c in doc["calls"] if c["task"] == "c2"]
    assert len(c2_calls) == 8 and all(c["ok"] for c in c2_calls)
    assert c2_calls[0]["labels"] == {"t1": "clear", "t2": "brief", "t3": "not_mentioned", "t4": "not_mentioned",
                                     "t5": "not_mentioned"} and c2_calls[0]["rejected"] == {"t5": "quote_not_found"}
    rows = {r["model"]: r for r in doc["summary"]}
    assert rows[CURRENT]["c2_accuracy"] == 1 and rows[OTHER]["c2_accuracy"] == 1 and rows[CURRENT]["c2_stable"] == 10
    assert rows[CURRENT]["passed_per_repeat"] == [2, 2] and rows[CURRENT]["stable_items"] == 2
    assert rows[OTHER]["passed_per_repeat"] == [0, 0] and rows[OTHER]["fail_reasons"] == {"missing_time": 4}
    assert rows[CURRENT]["json_valid_rate"] == 1 and rows[OTHER]["json_valid_rate"] == pytest.approx(12 / 13)   # 4 C2 + 4 re-asks + 5 coach, 1 not JSON
    # per clip and round: one C2 request, one re-ask for the rejected t5 quote, one coach request
    assert rows[CURRENT]["cost_usd"] == pytest.approx(4 * (3000 * 1e-7 + 400 * 4e-7) + 8 * (5000 * 1e-7 + 300 * 4e-7))
    assert rows[CURRENT]["cost_per_round_usd"] == pytest.approx(rows[CURRENT]["cost_usd"] / 4)
    assert doc["spent_usd"] == pytest.approx(sum(r["cost_usd"] for r in rows.values()))
    assert all("latency_s" in q for c in doc["calls"] for q in c["requests"])
    # same C2 (paired interval [0, 0] covers 0) -> both are candidates; the cheaper current model is picked
    assert doc["decision"]["verdict"] == "keep_current" and doc["decision"]["pick"] == CURRENT
    report = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "2/2 / 2/2" in report and "100.0%" in report and "D-091" in report
    # The next run counts what this one spent against the same 2 USD.
    assert lc.spent_before(out) == pytest.approx(doc["spent_usd"])


def test_budget_stops_before_a_request_that_could_pass_the_cap(setup):
    root, _clip_list, prices = setup
    spec = lc.coach_spec()
    system, _ = lc.system_prompt(spec)
    items = [lc.load_item(c, root / "runs" / c, spec, system) for c in ("clip_a", "clip_b")]
    price = lc.load_prices(prices, [CURRENT])
    ceiling = lc.cost(price[CURRENT], lc.tokens_estimate(items[0].system + items[0].user, 1.2), 8000)
    sent = []

    def stub(cfg, model, messages):
        sent.append(model)
        return reply(PASS)

    # Room for one request (it costs 0.00046 USD): the second must never be sent.
    budget = lc.Budget(limit=ceiling + 0.0001, spent=0.0)
    header = {"run_id": "r1", "clips": ["clip_a", "clip_b"], "repeats": 1, "prompt_revision": "x",
              "llm": {"temperature": 0}, "clip_list": {"consent": "TEST-ONLY", "path": "clips.txt", "sha256": "0" * 64}}
    doc = lc.run(items, [CURRENT], 1, price, budget, root / "out" / "r1", header, spec, stub)
    assert sent == [CURRENT] and doc["status"] == "budget_stop" and len(doc["calls"]) == 1
    assert doc["decision"]["verdict"] == "undecided"
    assert read_json(root / "out" / "r1" / "results.json")["status"] == "budget_stop"


def c2_row(model, acc_by_clip, coach=8.0, cost=0.001, lat=5.0, complete=True):
    scores = {f"c{i}|t{j}": acc for i, acc in enumerate(acc_by_clip) for j in range(4)}
    return {"model": model, "complete": complete, "passed_mean": coach, "c2_scores": scores,
            "c2_accuracy": sum(scores.values()) / len(scores), "cost_per_round_usd": cost,
            "round_latency_median_s": lat}


def test_decision_rule():
    top, flash = "vendor-z/top", "google/gemini-2.5-flash"
    eight = [1.0] * 8
    # 1) best is clearly better on C2 on every clip -> the interval excludes 0 -> best is picked
    d = lc.decide([c2_row(CURRENT, [0.5] * 8, cost=0.001), c2_row(top, eight, cost=0.02)])
    assert d["pick"] == top and d["verdict"] == "switch" and d["intervals"][CURRENT]["low"] > 0
    # 2) cannot tell apart (one clip differs) -> cheapest of the tied set
    d = lc.decide([c2_row(CURRENT, [0.75] + [1.0] * 7, cost=0.001), c2_row(top, eight, cost=0.02)])
    assert d["candidates"] == [top, CURRENT] and d["pick"] == CURRENT and d["verdict"] == "keep_current"
    # 3) the cheap one fails the coach by more than 2 items -> dropped
    d = lc.decide([c2_row(CURRENT, [0.75] + [1.0] * 7, coach=5, cost=0.001), c2_row(top, eight, coach=8, cost=0.02)])
    assert d["after_coach_check"] == [top] and d["pick"] == top
    # 4) close in price (within 20 %) -> the faster one
    d = lc.decide([c2_row(top, eight, cost=0.0011, lat=9.0), c2_row(flash, eight, cost=0.0010, lat=20.0)])
    assert d["pick"] == top
    # 5) over the monthly budget -> owner decides
    d = lc.decide([c2_row(top, eight, cost=0.06), c2_row(CURRENT, [0.0] * 8, cost=0.001)])
    assert d["verdict"] == "over_budget" and d["monthly_usd"] == pytest.approx(12.0)
    # incomplete or no C2 answers -> undecided
    assert lc.decide([c2_row(CURRENT, eight), c2_row(top, eight, complete=False)])["verdict"] == "undecided"
    assert lc.decide([c2_row(CURRENT, eight) | {"c2_accuracy": None}, c2_row(top, eight)])["verdict"] == "undecided"
    assert lc.decide([c2_row(CURRENT, eight)])["verdict"] == "undecided"


def test_paired_interval_resamples_whole_clips():
    a = {f"c{i}|t{j}": 1.0 for i in range(8) for j in range(4)}
    same = lc.paired_c2_interval(a, a)
    assert same == (0.0, 0.0, 0.0)
    b = dict(a) | {"c0|t0": 0.0, "c0|t1": 0.0}
    diff, low, high = lc.paired_c2_interval(a, b)
    assert diff == pytest.approx(2 / 32) and low == 0.0 and high > diff     # one clip only: interval touches 0
    assert lc.paired_c2_interval(a, b) == (diff, low, high)                 # fixed seed


def test_c2_input_is_exactly_what_the_pipeline_sends(setup, monkeypatch):
    root, _, _ = setup
    folder = root / "runs" / "clip_a"
    llm_cfg = lc.pipeline_config()["llm"]
    spec = lc.load_thresholds()["criteria"]["C2"]
    seen = {}

    def capture(system, user, **_kw):
        seen.update(system=system, user=user)
        raise llm_client.LLMError("stop")

    monkeypatch.setattr(llm_client, "chat_json", capture)
    item = lc.load_c2_item("clip_a", folder)
    with pytest.raises(llm_client.LLMError):
        lc.coverage.analyse(read_json(folder / "topics.json"), read_json(folder / "transcript.json"),
                            read_json(folder / "result.json")["duration_s"], None, llm_cfg, spec, reuse=False)
    monkeypatch.undo()
    sent = []

    def stub(cfg, model, messages):
        sent.append(messages)
        return reply(C2_ANSWER)

    with lc.model_env(CURRENT) as cfg:
        got = lc.run_c2_item(item, cfg, CURRENT, (1e-7, 4e-7), llm_cfg, spec, lc.Budget(1.0, 0.0), stub, 1.2)
    assert (sent[0][0]["content"], sent[0][1]["content"]) == (seen["system"], seen["user"])
    assert sent[0][0]["content"] + sent[0][1]["content"] == lc.c2_prompt_text(item, llm_cfg)
    assert "coverage" not in sent[0][1]["content"]           # earlier answers in result.json are never sent
    assert got["ok"] and got["labels"]["t1"] == "clear" and llm_client.chat_json is not None
    assert lc.client.chat_json.__name__ == "chat_json" and lc.client.chat_json.__module__ == llm_client.__name__


def test_answers_must_be_complete_and_valid(setup):
    root, _, _ = setup
    path = write_answers(root)
    assert len(lc.read_answers(path, ["clip_a", "clip_b"])) == 10
    with pytest.raises(lc.CompareError, match="clip_c"):
        lc.read_answers(path, ["clip_a", "clip_c"])
    path.write_text("clip_id,topic_id,label\nclip_a,t1,\nclip_a,t2,brief\n", encoding="utf-8")
    with pytest.raises(lc.CompareError, match="clip_a t1"):
        lc.read_answers(path, ["clip_a"])
    path.write_text("clip_id,topic_id,label\nclip_a,t1,partly\n", encoding="utf-8")
    with pytest.raises(lc.CompareError, match="partly"):
        lc.read_answers(path, ["clip_a"])


def test_reason_kinds_follow_the_coach_guard_messages():
    assert lc.reason_kind("focus: มีวลีต้องห้าม 'เกรด'") == "banned_phrase"
    assert lc.reason_kind("focus N1: ไม่ได้อ้างเวลาจากหลักฐาน") == "missing_time"
    assert lc.reason_kind("focus N1: เวลา 5 วินาทีไม่ตรงกับหลักฐานของเกณฑ์นี้") == "wrong_time"
    assert lc.reason_kind("plan: เขียนเวลานอกรูปแบบ [m:ss]") == "bare_time"
