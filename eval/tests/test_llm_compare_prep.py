"""eval.llm_compare_prep: transcript reused only when S1-S3 match the evaluation run; rater consensus. No LLM."""
import json
from types import SimpleNamespace

import pytest

from eval import llm_compare_prep as prep
from promptpres_shared.json_files import read_json

TOPICS = [{"id": "H01", "title": "ปัญหาและผู้ใช้", "order": 1, "key_point": "ใจความ"}]


def result(s1=4.2):
    return {"criteria": [{"code": "S1", "values": {"syllables_per_s": s1}}, {"code": "S2", "values": {"n": 1}},
                         {"code": "S3", "values": {"n": 0}}, {"code": "N1", "values": {"x": 9}}]}


def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def world(tmp_path, monkeypatch):
    clips = [SimpleNamespace(session_id=f"sc02_c{i}", video=tmp_path / f"c{i}.mp4", target_s=60.0, topics=TOPICS)
             for i in (1, 2)]
    monkeypatch.setattr(prep, "preflight", lambda root: clips)
    for c in clips:
        write(tmp_path / "eval" / c.session_id / "result.json", result())
    write(tmp_path / "runs" / "sc02_c1" / "result.json", result())                       # matches
    write(tmp_path / "runs" / "sc02_c1" / "transcript.json", {"words": ["dev"]})
    write(tmp_path / "runs" / "sc02_c2" / "result.json", result(s1=9.9))                # an older transcript
    write(tmp_path / "runs" / "sc02_c2" / "transcript.json", {"words": ["old"]})
    paths = {"root": tmp_path, "out": tmp_path / "inputs", "runs": tmp_path / "runs", "eval_run": tmp_path / "eval",
             "clip_list": tmp_path / "lists" / "clips.txt"}
    (tmp_path / "lists").mkdir()
    return paths


def test_reuses_matching_transcript_and_reanalyses_the_rest(world):
    calls = []

    def analyse(clip, _settings):
        calls.append(clip.session_id)
        return {"words": ["new"]}, result()

    done = prep.prepare(**world, analyse=analyse)
    assert done == ["sc02_c1", "sc02_c2"] and calls == ["sc02_c2"]
    out = world["out"]
    assert read_json(out / "sc02_c1" / "transcript.json") == {"words": ["dev"]}
    assert read_json(out / "sc02_c2" / "transcript.json") == {"words": ["new"]}
    assert read_json(out / "sc02_c2" / "topics.json") == TOPICS
    assert read_json(out / "sc02_c2" / "result.json") == result()
    lines = world["clip_list"].read_text(encoding="utf-8").splitlines()
    assert lines[-2:] == ["../inputs/sc02_c1", "../inputs/sc02_c2"]
    assert not any(line.startswith("consent:") for line in lines)        # the owner adds consent


def test_refuses_a_transcript_that_does_not_reproduce_the_evaluation(world):
    with pytest.raises(ValueError, match="sc02_c2"):
        prep.prepare(**world, analyse=lambda clip, _s: ({"words": ["x"]}, result(s1=1.0)))
    assert not (world["out"] / "sc02_c2").exists()


def test_llm_is_off_while_reanalysing(monkeypatch):
    monkeypatch.setenv("PROMPTPRES_PILOT_LLM", "approved")
    monkeypatch.delenv("PROMPTPRES_MODE", raising=False)
    from promptpres_shared.settings import llm_enabled
    with prep.llm_off():
        assert not llm_enabled()
    assert llm_enabled()
    import os
    assert os.environ["PROMPTPRES_PILOT_LLM"] == "approved" and "PROMPTPRES_MODE" not in os.environ


def test_consensus_keeps_agreement_and_blanks_disagreement(tmp_path):
    head = "clip_id,topic_id,topic_title,key_point,label,note\n"
    a = tmp_path / "a.csv"
    b = tmp_path / "b.csv"
    a.write_text(head + "c1,H01,t,,clear,\nc1,H02,t,,brief,\nc1,H03,t,,not_mentioned,\n", encoding="utf-8")
    b.write_text(head + "c1,H01,t,,clear,\nc1,H02,t,,clear,\nc1,H03,t,,not_mentioned,\n", encoding="utf-8")
    out = tmp_path / "gt.csv"
    rep = prep.consensus(a, b, out)
    assert rep["n"] == 3 and rep["agree_pct"] == pytest.approx(200 / 3) and rep["disagree"] == ["c1 H02"]
    rows = out.read_text(encoding="utf-8").splitlines()
    assert rows[1].endswith("clear,") and ",,A=brief B=clear" in rows[2]
    b.write_text(head + "c1,H01,t,,clear,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="ไม่ตรงกัน"):
        prep.consensus(a, b, out)
    b.write_text(head + "c1,H01,t,,partly,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="partly"):
        prep.consensus(a, b, out)
