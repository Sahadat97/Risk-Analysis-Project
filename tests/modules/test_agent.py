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


def test_set_dashboard_proposes_and_changes_nothing(tmp_path):
    t = _tools(tmp_path)
    assert t.set_dashboard(makes="BMW", fuel_types=["diesel"])["listings_shown"] == 1
    t.set_dashboard(age_max=5)  # builds on the proposal so far
    assert t.proposal == {"makes": ["bmw"], "fuel_types": ["diesel"], "age_min": 0, "age_max": 5} and t.state == t.default
    before = t.filters
    result, error = t.call("set_dashboard", {"makes": ["Tesla"]})
    assert error and "not a make" in json.loads(result)["error"] and t.filters == before
    assert t.call("set_dashboard", {"age_min": 5, "age_max": 2})[1] and t.filters == before
    t.set_dashboard(reset=True)
    assert t.filters == t.default


def test_listing_stats_and_other_tools(tmp_path):
    t = _tools(tmp_path, rag=lambda: SimpleNamespace(ask=lambda q: {"answer": "Recall 1", "citations": ["recall/1"], "answerable": True}))
    s = t.listing_stats(makes=["audi"])
    assert s["listings"] == 2 and s["median_asking_price"] == 22500 and "note" in s
    assert t.listing_stats()["listings"] == 4  # all ages by default, unlike the dashboard
    assert t.watch_list("bmw")["models"][0]["watch"] is True
    assert "8.9%" in t.findings("residual_value")["text"] and "2 wrong" in t.findings("document_questions")["text"]
    assert t.call("findings", {"topic": "listing_text_extraction"})[1]  # not run in this folder
    assert t.ask_documents("q")["sources"] == ["recall/1"]
    assert t.call("drop_table", {})[1] == "unknown tool" and t.call("findings", {"bad": 1})[1] == "missing required argument: topic; unknown argument: bad"


def test_agent_loop_uses_tools_caches_and_stops(tmp_path):
    t = _tools(tmp_path)
    replies = [{"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "set_dashboard", "arguments": {"makes": ["bmw"]}}}]}},
               {"message": {"role": "assistant", "content": "Showing BMW."}}]
    sent = []
    send = lambda body: (sent.append(body), replies[len(sent) - 1])[1]
    agent = Agent(SETTINGS, "sys", t, tmp_path / "c.jsonl", tmp_path / "log.jsonl", send)
    r = agent.run("show bmw")
    assert r["answer"] == "Showing BMW." and r["filters"]["makes"] == ["bmw"] and r["proposal"]["makes"] == ["bmw"] and len(sent) == 2
    assert t.state["makes"] == []  # the dashboard applies a proposal, not the agent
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


def test_evaluate_writes_results_named_by_set_version_and_backend(tmp_path):
    from src.modules.agent.run import evaluate, make_tools
    import pytest
    with pytest.raises(KeyError, match="unknown tools backend"):
        make_tools(None, {}, "grpc", {})
    t = _tools(tmp_path)
    t.name = "mcp"
    (tmp_path / "tasks.yaml").write_text("- {id: data-01, task: 'how many bmw?', tools: [listing_stats], expect: ['2']}\n")
    (tmp_path / "data" / "clean" / "XX").mkdir(parents=True)
    reply = iter([{"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "listing_stats", "arguments": {"makes": ["bmw"]}}}]}},
                  {"message": {"role": "assistant", "content": "There are 2 BMW listings."}}])
    agent = Agent(SETTINGS, "sys", t, tmp_path / "c.jsonl", None, lambda body: next(reply))
    agent.task_sets = {"dev": "tasks.yaml"}
    cfg = SimpleNamespace(root=tmp_path, country="XX", output_dir=tmp_path / "reports")
    evaluate(cfg, agent, "dev")
    summary = json.loads((tmp_path / "reports/agent/eval_dev_t_mcp.json").read_text())
    assert summary["passed"] == 1 and summary["backend"] == "mcp" and summary["median_seconds_per_tool_call"] is not None
    assert "tools mcp" in (tmp_path / "reports/agent/results_dev_t_mcp.md").read_text()
    assert (tmp_path / "data/clean/XX/agent_answers_dev_t_mcp.json").exists()


def test_ask_tasks_and_a_custom_reminder(tmp_path):
    asked = {"steps": [], "answer": "Which model do you mean?", "filters": {"makes": []}}
    assert score({"ask": True, "state": {"makes": []}}, asked)["passed"]
    assert not score({"ask": True, "state": {"makes": []}}, {**asked, "answer": "The Golf is on it."})["passed"]
    assert not score({"ask": True, "state": {"makes": []}}, {**asked, "filters": {"makes": ["bmw"]}})["passed"]
    t = _tools(tmp_path)
    sent = []
    replies = iter([{"message": {"role": "assistant", "content": "Which car?"}}, {"message": {"role": "assistant", "content": "Which car do you mean?"}}])
    run = Agent({**SETTINGS, "require_tool": True, "reminder": "ASK OR LOOK"}, "sys", t, tmp_path / "h.jsonl", None,
                lambda body: (sent.append(body), next(replies))[1]).run("recall for my car?", history=[{"role": "user", "content": "hi"}])
    assert sent[1]["messages"][-1]["content"] == "ASK OR LOOK" and sent[0]["messages"][1]["content"] == "hi"
    assert run["answer"] == "Which car do you mean?"


def test_evaluate_gives_the_reply_to_a_question_and_scores_the_finished_request(tmp_path):
    from src.modules.agent.run import evaluate
    t = _tools(tmp_path)
    (tmp_path / "tasks.yaml").write_text(
        "- {id: ask-01, task: 'how many of that make?', ask: true, reply: 'BMW', then: {tools: [listing_stats], expect: ['2']}}\n"
        "- {id: ask-02, task: 'how many of them?', ask: true, reply: 'Audi', then: {tools: [listing_stats], expect: ['2']}}\n")
    (tmp_path / "data" / "clean" / "XX").mkdir(parents=True)
    say = lambda text: {"message": {"role": "assistant", "content": text}}
    sent, reply = [], iter([say("Which make?"), {"message": {"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "listing_stats", "arguments": {"makes": ["bmw"]}}}]}}, say("There are 2."), say("There are 4.")])
    agent = Agent(SETTINGS, "sys", t, tmp_path / "c.jsonl", None, lambda body: (sent.append(body), next(reply))[1])
    agent.task_sets = {"dev": "tasks.yaml"}
    evaluate(SimpleNamespace(root=tmp_path, country="XX", output_dir=tmp_path / "reports"), agent, "dev")
    summary = json.loads((tmp_path / "reports/agent/eval_dev_t.json").read_text())
    assert summary["finished_after_reply"] == [1, 2] and summary["passed"] == 1
    assert [m["content"] for m in sent[1]["messages"]][:4] == ["sys", "how many of that make?", "Which make?", "BMW"]
