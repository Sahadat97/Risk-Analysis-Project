import json
from types import SimpleNamespace

import pandas as pd

from src.modules.agent.agent import STOPPED, Agent
from src.modules.agent.run import score
from src.modules.agent.tools import Tools

SETTINGS = {"ollama_url": "", "model": "m", "prompt_version": "t", "seed": 1, "num_ctx": 100, "max_steps": 4, "max_tool_chars": 2000}


def _tools(tmp_path, rag=None):
    cars = pd.DataFrame({"make": ["bmw", "bmw", "audi", "audi"], "fuel_type": ["diesel", "petrol", "electric", "petrol"],
                         "age_years": [1.5, 4.0, 2.2, 12.0], "price": [30000, 20000, 40000, 5000], "mileage_km": [20000, 60000, 15000, 150000]})
    watch = pd.DataFrame({"model_key": ["BMW 3 SERIES", "AUDI A4"], "powertrain": ["combustion"] * 2, "defect_score": [0.7, 0.3],
                          "retention_36m": [0.54, 0.6], "watch": [True, False]})
    (tmp_path / "rag").mkdir()
    (tmp_path / "rag" / "findings.md").write_text("v2 gave 2 wrong answers")
    o = SimpleNamespace(cfg=SimpleNamespace(currency="EUR"), tables={"service_risk/watch_list": watch}, dir=tmp_path,
                        findings={m: ("intro", [("Price error", "8.9%", "asking prices")]) for m in ("residual_value", "service_risk", "insurance", "powertrain")})
    t = Tools(o, cars, {}, rag)
    t.state.update(t.default)
    return t


def test_set_dashboard_checks_and_changes_only_what_is_given(tmp_path):
    t = _tools(tmp_path)
    assert t.set_dashboard(makes="BMW", fuel_types=["diesel"])["listings_shown"] == 1
    t.set_dashboard(age_max=5)
    assert t.state == {"makes": ["bmw"], "fuel_types": ["diesel"], "age_min": 0, "age_max": 5}
    before = dict(t.state)
    result, error = t.call("set_dashboard", {"makes": ["Tesla"]})
    assert error and "not a make" in json.loads(result)["error"] and t.state == before
    assert t.call("set_dashboard", {"age_min": 5, "age_max": 2})[1] and t.state == before
    t.set_dashboard(reset=True)
    assert t.state == t.default


def test_listing_stats_and_other_tools(tmp_path):
    t = _tools(tmp_path, rag=lambda: SimpleNamespace(ask=lambda q: {"answer": "Recall 1", "citations": ["recall/1"], "answerable": True}))
    s = t.listing_stats(makes=["audi"])
    assert s["listings"] == 2 and s["median_asking_price"] == 22500 and "note" in s
    assert t.listing_stats()["listings"] == 4  # all ages by default, unlike the dashboard
    assert t.watch_list("bmw")["models"][0]["watch"] is True
    assert "8.9%" in t.findings("residual_value")["text"] and "2 wrong" in t.findings("document_questions")["text"]
    assert t.call("findings", {"topic": "listing_text_extraction"})[1]  # not run in this folder
    assert t.ask_documents("q")["sources"] == ["recall/1"]
    assert t.call("drop_table", {})[1] == "unknown tool" and t.call("findings", {"bad": 1})[1] == "bad arguments"


def test_agent_loop_uses_tools_caches_and_stops(tmp_path):
    t = _tools(tmp_path)
    replies = [{"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "set_dashboard", "arguments": {"makes": ["bmw"]}}}]}},
               {"message": {"role": "assistant", "content": "Showing BMW."}}]
    sent = []
    send = lambda body: (sent.append(body), replies[len(sent) - 1])[1]
    agent = Agent(SETTINGS, "sys", t, tmp_path / "c.jsonl", tmp_path / "log.jsonl", send)
    r = agent.run("show bmw")
    assert r["answer"] == "Showing BMW." and r["filters"]["makes"] == ["bmw"] and len(sent) == 2
    assert sent[1]["messages"][-1]["role"] == "tool"
    t.set_dashboard(reset=True)
    again = Agent(SETTINGS, "sys", t, tmp_path / "c.jsonl", None, lambda body: 1 / 0).run("show bmw")  # all from cache
    assert again["answer"] == "Showing BMW." and len((tmp_path / "log.jsonl").read_text().splitlines()) == 1
    loop = {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "watch_list", "arguments": {}}}]}}
    r = Agent(SETTINGS, "sys", t, tmp_path / "d.jsonl", None, lambda body: loop).run("loop")
    assert r["answer"] == STOPPED and r["stopped"] == "step limit"
    assert [s["error"] for s in r["steps"] if s["kind"] == "tool"][1:] == ["repeated call"] * 3


def test_score():
    run = {"steps": [{"kind": "tool", "tool": "listing_stats"}], "answer": "There are 19,572 listings.", "filters": {"makes": []}}
    assert score({"tools": ["listing_stats"], "expect": ["19572"]}, run)["passed"]
    assert not score({"tools": ["set_dashboard"], "expect": ["19572"]}, run)["passed"]
    assert score({"decline": True}, {**run, "answer": "I do not have that data."})["passed"]


def test_v2_sends_the_model_back_once_if_it_skips_tools(tmp_path):
    t = _tools(tmp_path)
    guess = {"message": {"role": "assistant", "content": "About 2 minutes."}}
    look = {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "findings", "arguments": {"topic": "residual_value"}}}]}}
    done = {"message": {"role": "assistant", "content": "8.9%."}}
    replies = iter([guess, look, done])
    r = Agent({**SETTINGS, "require_tool": True}, "sys", t, tmp_path / "e.jsonl", None, lambda body: next(replies)).run("error?")
    assert r["answer"] == "8.9%." and [s["kind"] for s in r["steps"]] == ["model", "reminder", "model", "tool", "model"]
    stubborn = Agent({**SETTINGS, "require_tool": True}, "sys", t, tmp_path / "f.jsonl", None, lambda body: guess).run("lease rate?")
    assert stubborn["answer"] == "About 2 minutes." and sum(s["kind"] == "reminder" for s in stubborn["steps"]) == 1
    assert Agent(SETTINGS, "sys", t, tmp_path / "g.jsonl", None, lambda body: guess).run("x")["answer"] == "About 2 minutes."
