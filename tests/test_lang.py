import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("langchain_ollama", reason="needs requirements-lang.txt")

from langchain_core.utils.function_calling import convert_to_openai_tool

from src.lang.adapters import RagRetriever, chat_model, make_tools
from src.lang.graph import GraphAgent
from src.modules.agent.agent import Agent
from src.modules.agent.tools import Tools
from src.modules.rag.pipeline import Rag


@pytest.fixture
def backend(tmp_path):
    cars = pd.DataFrame({"make": ["bmw", "bmw", "audi"], "fuel_type": ["diesel", "petrol", "electric"],
                         "age_years": [1.5, 4.0, 2.2], "price": [30000, 20000, 40000], "mileage_km": [20000, 60000, 15000]})
    watch = pd.DataFrame({"model_key": ["BMW 3 SERIES"], "powertrain": ["combustion"], "defect_score": [0.7],
                          "retention_36m": [0.54], "watch": [True]})
    o = SimpleNamespace(cfg=SimpleNamespace(currency="EUR"), tables={"service_risk/watch_list": watch}, dir=tmp_path,
                        findings={"insurance": ("intro", [])})
    b = Tools(o, cars, {})
    b.state.update(b.default)
    return b


def call(tools, name, args):
    tool = next(t for t in tools if t.name == name)
    return tool.invoke({"type": "tool_call", "id": "1", "name": name, "args": args})


@pytest.mark.parametrize("name, args", [
    ("listing_stats", {}),
    ("listing_stats", {"makes": "BMW, audi", "age_max": "3"}),   # sloppy but accepted
    ("listing_stats", {"makes": ["bwm"]}),                       # unknown make
    ("listing_stats", {"age_min": "old"}),
    ("listing_stats", {"colour": "red"}),                        # unknown field, ignored
    ("watch_list", {"make": "bmw"}),
    ("watch_list", {"model": "x5"}),                             # unknown field, refused
    ("findings", {"topic": "insurance"}),
    ("findings", {}),                                            # missing field
    ("ask_documents", {"question": "recall?"}),                  # no search loaded
])
def test_wrapped_tool_gives_the_same_text_and_error(backend, name, args):
    text, error = backend.call(name, args)
    message = call(make_tools(backend), name, args)
    assert message.content == text
    assert message.status == ("error" if error else "success")


def test_dashboard_change_stays_a_proposal(backend):
    before = dict(backend.state)
    out = json.loads(call(make_tools(backend), "set_dashboard", {"makes": ["bmw"]}).content)
    assert backend.proposal == out["filters"] and out["filters"]["makes"] == ["bmw"]
    assert backend.state == before


def test_model_sees_the_same_tool_definitions(backend):
    assert [convert_to_openai_tool(t) for t in make_tools(backend)] == backend.specs()


def test_retriever_keeps_the_order_of_the_search():
    corpus = pd.DataFrame({"doc_id": ["r1", "r2", "c1"], "kind": ["recall", "recall", "complaint"],
                           "text": ["airbag recall", "brake recall", "brake noise complaint"]})
    s = {"search": {"per_kind": {"recall": 2, "complaint": 1}, "candidates": 3, "rrf_k": 60, "top_k": 2},
         "llm": {"rerank_chars": 100, "rerank_prompt": ""}}
    vectors = np.eye(3)
    embedder = SimpleNamespace(query=lambda q: vectors[1])
    llm = SimpleNamespace(ask=lambda *a: {"data": {"best": [3, 1]}})
    rag = Rag(corpus, vectors, embedder, llm, s)
    rows = rag.candidates("brake", vectors[1])
    plain = RagRetriever(rag=rag, rerank=False).invoke("brake")
    best = RagRetriever(rag=rag).invoke("brake")
    assert [d.metadata["row"] for d in plain] == rows
    assert [d.id for d in best] == [rag.ids[i] for i in rag.rerank("brake", rows)] == [rag.ids[rows[2]], rag.ids[rows[0]]]
    assert best[0].page_content == rag.texts[rows[2]]


def test_model_options_match_the_agent():
    m = chat_model({"model": "m", "ollama_url": "http://localhost:1", "seed": 42, "num_ctx": 8192})
    assert (m.temperature, m.seed, m.num_ctx, m.num_predict, m.reasoning) == (0, 42, 8192, 400, False)


# ---- the agent as a graph -------------------------------------------------------------------------------------------
def say(text):
    return {"role": "assistant", "content": text}


def use(*calls):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls]}


BMW = ("listing_stats", {"makes": ["bmw"]})


@pytest.mark.parametrize("replies, require_tool, kinds", [
    ([use(BMW), say("2 listings.")], True, ["model", "tool", "model"]),
    ([say("About 5."), use(BMW), say("2.")], True, ["model", "reminder", "model", "tool", "model"]),     # sent back once
    ([say("About 5."), say("Still 5.")], True, ["model", "reminder", "model"]),                          # only once
    ([say("About 5.")], False, ["model"]),
    ([say("")], False, ["model"]),                                                                        # empty answer
    ([use(BMW, ("watch_list", {})), say("Done.")], True, ["model", "tool", "tool", "model"]),            # two in one reply
    ([use(BMW, BMW), say("Done.")], True, ["model", "tool", "tool", "model"]),                           # repeated in one reply
    ([use(("drop_table", {})), use(("findings", {})), say("Not possible.")], True, ["model", "tool", "model", "tool", "model"]),
    ([use(("set_dashboard", {"makes": ["bmw"]})), use(("set_dashboard", {"age_max": 3})), say("Set.")], True, ["model", "tool"] * 2 + ["model"]),
    ([use(BMW)] * 4, True, ["model", "tool"] * 4),                                                       # step limit
    ([say("?"), use(BMW), use(("watch_list", {})), use(("findings", {"topic": "insurance"}))], True,
     ["model", "reminder", "model", "tool", "model", "tool", "model", "tool"]),                          # step limit after a reminder
])
def test_graph_follows_the_same_rules_as_the_loop(backend, tmp_path, replies, require_tool, kinds):
    from src.lang.check import outcome, replay
    s = {"ollama_url": "", "model": "m", "prompt_version": "t", "seed": 1, "num_ctx": 100, "max_steps": 4, "max_tool_chars": 60, "require_tool": require_tool}
    script = iter(replies)
    own, graph, same_messages = replay(Agent(s, "sys", backend, tmp_path / "c.jsonl", None, lambda body: {"message": next(script)}), "q",
                                       [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}])
    assert [x["kind"] for x in graph["steps"]] == kinds
    assert outcome(own) == outcome(graph) and same_messages
    assert (own["engine"], graph["engine"]) == ("loop", "graph")


def test_graph_saves_replies_and_logs_runs(backend, tmp_path):
    from langchain_core.messages import AIMessage
    s = {"ollama_url": "", "model": "m", "prompt_version": "t", "seed": 1, "num_ctx": 100, "max_steps": 4, "max_tool_chars": 2000}
    replies = iter([AIMessage("", tool_calls=[{"name": BMW[0], "args": BMW[1], "id": "a"}]), AIMessage("2 listings.")])
    make = lambda model: GraphAgent(s, "sys", backend, tmp_path / "c.jsonl", tmp_path / "log.jsonl", SimpleNamespace(invoke=model))
    first = make(lambda m: next(replies)).run("how many bmw?")
    again = make(lambda m: 1 / 0).run("how many bmw?")
    assert first["answer"] == again["answer"] == "2 listings."
    assert [x["cached"] for x in again["steps"] if x["kind"] == "model"] == [True, True]
    assert len((tmp_path / "log.jsonl").read_text().splitlines()) == 2
