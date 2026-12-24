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


# ---- pauses (prompt v4) ---------------------------------------------------------------------------------------------
def pausing(backend, tmp_path, *replies, sent=None):
    from langchain_core.messages import AIMessage

    from src.lang.check import as_ai
    s = {"ollama_url": "", "model": "m", "prompt_version": "v4", "seed": 1, "num_ctx": 100, "max_steps": 4, "max_tool_chars": 2000,
         "require_tool": True, "pause": {"ask": True, "approve": True}}
    script = iter(replies)

    def model(messages):
        if sent is not None:
            sent.append([(m.type, m.content) for m in messages])
        r = next(script)
        return AIMessage(r) if isinstance(r, str) else as_ai(r)
    agent = GraphAgent(s, "sys", backend, tmp_path / f"{len(list(tmp_path.iterdir()))}.jsonl", None, SimpleNamespace(invoke=model))
    agent.save_chats(tmp_path / "chats.sqlite")
    return agent


def test_a_question_waits_for_the_user_and_is_not_overridden(backend, tmp_path):
    sent = []
    agent = pausing(backend, tmp_path, "Which make?", use(BMW), "2 listings.", sent=sent)
    r = agent.run("How many of that make?", thread="t")
    assert r["waiting"] == {"kind": "question", "text": "Which make?"} and r["answer"] == "Which make?"
    assert [s["kind"] for s in r["steps"]] == ["model"] and r["filters"] == backend.default  # no reminder, no guess
    done = agent.resume("t", "BMW")
    assert done["answer"] == "2 listings." and done["waiting"] is None and done["question"] == "How many of that make?"
    assert [s["kind"] for s in done["steps"]] == ["model", "asked", "model", "tool", "model"]
    assert sent[1] == [("system", "sys"), ("human", "How many of that make?"), ("ai", "Which make?"), ("human", "BMW")]
    with pytest.raises(ValueError, match="nothing is waiting"):
        agent.resume("t", "again")


def test_an_answer_without_a_lookup_or_question_is_still_sent_back(backend, tmp_path):
    r = pausing(backend, tmp_path, "About 5.", use(BMW), "2.").run("How many BMW?")
    assert [s["kind"] for s in r["steps"]] == ["model", "reminder", "model", "tool", "model"] and r["waiting"] is None


@pytest.mark.parametrize("yes", [True, False])
def test_new_filters_need_approval(backend, tmp_path, yes):
    before, wanted = dict(backend.default), {**backend.default, "makes": ["bmw"]}
    agent = pausing(backend, tmp_path, use(("set_dashboard", {"makes": ["bmw"]})), "Showing BMW.")
    r = agent.run("Show BMW", thread="t")
    assert r["waiting"]["kind"] == "approval" and r["waiting"]["filters"] == wanted
    assert backend.state == before  # nothing applied yet
    with pytest.raises(ValueError, match="True or False"):
        agent.resume("t", "maybe")
    done = agent.resume("t", yes)
    assert backend.state == done["filters"] == (wanted if yes else before) and done["proposal"] is None
    assert done["answer"] == ("Showing BMW." if yes else "I left the filters as they were.")


def test_no_approval_when_the_filters_would_not_change(backend, tmp_path):
    assert pausing(backend, tmp_path, use(("set_dashboard", {"reset": True})), "Reset.").run("Reset")["waiting"] is None


def test_a_paused_conversation_survives_a_restart(backend, tmp_path):
    pausing(backend, tmp_path, use(("set_dashboard", {"makes": ["bmw"]})), "Showing BMW.").run("Show BMW", thread="t")
    backend.state.clear(), backend.state.update(backend.default)
    backend.proposal = None  # as in a new process
    sent = []
    agent = pausing(backend, tmp_path, use(("set_dashboard", {"fuel_types": ["diesel"]})), "Only diesel.", sent=sent)
    assert agent.waiting("t")["kind"] == "approval" and agent.waiting("other") is None
    assert agent.resume("t", True)["filters"]["makes"] == ["bmw"]
    r = agent.run("Only diesel", thread="t")
    assert r["proposal"] == {**backend.default, "makes": ["bmw"], "fuel_types": ["diesel"]}  # builds on the approved filters
    assert sent[0] == [("system", "sys"), ("human", "Show BMW"), ("ai", "Showing BMW."), ("human", "Only diesel")]
    assert [s["kind"] for s in r["steps"]] == ["model", "tool", "model"]  # only this question's steps


def test_a_new_question_drops_an_open_approval(backend, tmp_path):
    agent = pausing(backend, tmp_path, use(("set_dashboard", {"makes": ["bmw"]})), "Showing BMW.", use(BMW), "2.")
    agent.run("Show BMW", thread="t")
    r = agent.run("How many BMW?", thread="t")
    assert r["waiting"] is None and r["answer"] == "2." and r["filters"] == backend.default == backend.state


def test_the_model_sees_only_the_last_few_things_said(backend, tmp_path):
    sent = []
    agent = pausing(backend, tmp_path, *[x for i in range(4) for x in (f"guess {i}", use(BMW), f"answer {i}")], sent=sent)
    for i in range(4):
        agent.run(f"question {i}", thread="t")
    assert sent[-3] == [("system", "sys"), ("human", "question 1"), ("ai", "answer 1"), ("human", "question 2"), ("ai", "answer 2"), ("human", "question 3")]


def test_chat_command_asks_approves_and_continues(backend, tmp_path):
    from src.lang.chat import talk
    shown, typed = [], iter(["Show that make", "BMW", "perhaps", "yes", "exit"])
    agent = pausing(backend, tmp_path, "Which make?", use(("set_dashboard", {"makes": ["bmw"]})), "Showing BMW.")
    talk(agent, "t", lambda prompt: next(typed), shown.append)
    assert shown[:2] == ["agent> Which make?", "agent> Showing BMW."] and shown[-1].startswith("[filters now]") and backend.state["makes"] == ["bmw"]


def test_a_pausing_prompt_needs_the_graph():
    from src.modules.agent.run import build
    with pytest.raises(KeyError, match="--engine graph"):
        build("DE", version="v4", outputs=SimpleNamespace(), cars=pd.DataFrame({"make": ["bmw"], "fuel_type": ["diesel"], "age_years": [1.0]}))


# ---- document questions with a retry --------------------------------------------------------------------------------
def retry_rag(replies: dict):
    """`replies`: task name -> list of model replies, used in order. Two documents; the search for "tail" finds the second."""
    from src.lang.rag_graph import RetryRag
    corpus = pd.DataFrame({"doc_id": ["r1", "r2"], "kind": ["recall", "recall"], "text": ["Recall one for brakes.", "Recall two for the tail light bulb."]})
    s = {"search": {"per_kind": {"recall": 1}, "candidates": 1, "rrf_k": 60, "top_k": 2},
         "llm": {"rerank_chars": 100, "rerank_prompt": "", "answer_prompt_v2": "V2.", "retry_prompt": "SHORT.", "verify_prompt": "", "reword_prompt": ""}}
    asked = []

    def ask(task, system, user, schema):
        asked.append((task, system, user))
        return {"data": replies[task].pop(0), "error": None}
    embedder = SimpleNamespace(query=lambda q: np.eye(2)[1 if "tail" in q else 0])
    return RetryRag(Rag(corpus, np.eye(2), embedder, SimpleNamespace(ask=ask), s)), asked


def found(doc, quote, answer):
    return {"evidence": [{"document": doc, "quote": quote}], "answer": answer, "answerable": True}


OK, NOT_OK = ({"reason": "", "supported": x, "right_subject": True} for x in (True, False))


def test_retry_rewords_and_keeps_the_documents_already_read():
    rag, asked = retry_rag({"rerank": [{"best": [1]}, {"best": [2]}], "answer v2": [found(1, "Recall one for brakes", "One."), found(1, "the tail light bulb", "Recall two.")],
                            "verify": [NOT_OK, OK], "reword": [{"query": "tail light"}]})
    r = rag.ask("Which recall is about brakes at the rear lamp?")
    assert r["answerable"] and r["answer"] == "Recall two." and r["citations"] == ["r2"] and r["query"] == "tail light"
    assert r["first"]["stopped_by"] == "verify" and not r["first"]["answerable"]
    second = [a for a in asked if a[0] == "rerank"][1][2]
    assert "Recall one" in second and "Recall two" in second and "rear lamp" in second  # both documents, the question as asked
    assert [a[1] for a in asked if a[0] == "answer v2"] == ["V2.", "V2.SHORT."]


def test_no_retry_when_answered_or_declined():
    rag, asked = retry_rag({"rerank": [{"best": [1]}], "answer v2": [found(1, "Recall one for brakes", "One.")], "verify": [OK]})
    r = rag.ask("brakes?")
    assert r["answerable"] and r["query"] is None and "reword" not in [a[0] for a in asked]
    rag, asked = retry_rag({"rerank": [{"best": [1]}], "answer v2": [{"evidence": [], "answer": "Not there.", "answerable": False}]})
    assert rag.ask("brakes?")["stopped_by"] == "declined" and "reword" not in [a[0] for a in asked]


def test_retry_happens_once_and_keeps_the_checks():
    rag, _ = retry_rag({"rerank": [{"best": [1]}] * 2, "answer v2": [found(1, "not in the text at all", "One."), found(1, "Recall one for brakes", "It has 7.")],
                        "reword": [None]})  # an unusable rewording falls back to the question
    r = rag.ask("brakes?")
    assert not r["answerable"] and r["first"]["stopped_by"] == "quote" and r["stopped_by"] == "number" and r["query"] == "brakes?"


# ---- LangSmith: off by default, and what leaves the computer when on -------------------------------------------------
@pytest.fixture
def smith():
    """A stand-in for the LangSmith server. `sent` collects the raw bodies it is sent."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    sent = []

    class Handler(BaseHTTPRequestHandler):
        def _reply(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.command != "GET":
                sent.append((self.path, body.decode("utf-8", "replace")))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"batch_ingest_config": {"use_multipart_endpoint": false, "size_limit": 100, "size_limit_bytes": 20000000,'
                             b' "scale_up_qsize_trigger": 1000, "scale_up_nthreads_limit": 4, "scale_down_nempty_trigger": 4}}')
        do_GET = do_POST = do_PATCH = _reply

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}", sent=sent)
    server.shutdown()
    server.server_close()


def traced_run(backend, tmp_path, trace, fail=False):
    """One question with a LangChain model, so its call is traced too. SECRET words stand for text that must stay private."""
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

    from src.lang.check import as_ai

    def replies():
        yield as_ai(use(BMW))
        if fail:
            raise RuntimeError("SECRETERROR")
        yield as_ai({"content": "SECRETANSWER"})
    agent = GraphAgent({"model": "m", "num_ctx": 1, "seed": 0, "prompt_version": "v2", "max_steps": 4, "max_tool_chars": 4000, "ollama_url": ""},
                       "SECRETPROMPT", backend, tmp_path / "c.jsonl", None, GenericFakeChatModel(messages=replies()))
    agent.trace = trace
    return agent.run("SECRETQUESTION", thread="SECRETTHREAD")


def test_nothing_is_sent_by_default_even_if_the_computer_has_tracing_on(backend, tmp_path, smith, monkeypatch):
    from langsmith import utils

    from src.lang.tracing import Trace
    for k, v in {"LANGSMITH_TRACING": "true", "LANGSMITH_API_KEY": "k", "LANGSMITH_ENDPOINT": smith.url}.items():
        monkeypatch.setenv(k, v)
    utils.get_env_var.cache_clear()
    try:
        assert utils.tracing_is_enabled()  # the switch LangGraph would follow on its own
        assert traced_run(backend, tmp_path, Trace())["answer"] == "SECRETANSWER"
        from langchain_core.tracers.langchain import get_client, wait_for_all_tracers
        wait_for_all_tracers()
        get_client().flush()
        assert smith.sent == []
    finally:
        monkeypatch.undo()
        utils.get_env_var.cache_clear()


@pytest.mark.parametrize("fail", [False, True])
def test_steps_mode_sends_the_steps_without_any_text(backend, tmp_path, smith, fail):
    from src.lang.tracing import Trace
    trace = Trace("steps", api_url=smith.url, api_key="k")
    if fail:
        with pytest.raises(RuntimeError):
            traced_run(backend, tmp_path, trace, fail=True)
    else:
        traced_run(backend, tmp_path, trace)
    trace.close()
    body = " ".join(b for _, b in smith.sent)
    assert '"tools"' in body and '"listing_stats"' in body and '"fleetrisk_agent"' in body and "prompt_version" in body
    assert "end_time" in body and ("text not sent" in body) == fail
    for private in ("SECRET", "bmw", "BMW", "median", "description", str(tmp_path)):
        assert private not in body, private


def test_steps_mode_keeps_only_approved_fields():
    from src.lang.tracing import _without_text
    run = {"id": "1", "name": "ChatOllama", "new_field": "SECRET", "tags": ["SECRET"], "inputs": {"a": "SECRET"},
           "extra": {"invocation_params": {"tools": "SECRET"}, "metadata": {"thread_id": "SECRET", "ls_model_name": "m"}}}
    assert _without_text(run) == {"id": "1", "name": "ChatOllama", "extra": {"metadata": {"ls_model_name": "m"}}}


def test_full_mode_sends_the_text(backend, tmp_path, smith):
    from src.lang.tracing import Trace
    trace = Trace("full", api_url=smith.url, api_key="k")
    traced_run(backend, tmp_path, trace)
    trace.close()
    body = " ".join(b for _, b in smith.sent)
    assert "SECRETQUESTION" in body and "SECRETANSWER" in body and "SECRETPROMPT" in body


def test_search_model_calls_are_steps_without_text(smith):
    from src.lang.rag_graph import RetryRag
    from src.lang.tracing import Trace
    rag, _ = retry_rag({"rerank": [{"best": [1]}], "answer v2": [found(1, "Recall one for brakes", "One.")], "verify": [OK]})
    trace = Trace("steps", api_url=smith.url, api_key="k")
    assert RetryRag(rag.rag, trace).ask("SECRETQUESTION")["answerable"]
    trace.close()
    body = " ".join(b for _, b in smith.sent)
    assert '"rerank"' in body and '"verify"' in body and "SECRET" not in body and "Recall" not in body


def test_tracing_needs_a_key_and_a_known_mode(monkeypatch):
    from src.lang.tracing import Trace
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    with pytest.raises(KeyError, match="LANGSMITH_API_KEY"):
        Trace("steps")
    with pytest.raises(KeyError, match="unknown trace mode"):
        Trace("everything")


def test_dataset_upload_splits_rows_and_is_not_repeated(tmp_path):
    from src.lang.datasets import dataset, send
    f = tmp_path / "t.yaml"
    f.write_text("- {id: ask-01, task: Hi, reply: BMW, expect: ['1']}\n- {id: none-01, question: Why, relevant: []}\n")
    title, ex = dataset("agent/t", f)
    assert ex[0]["inputs"] == {"task": "Hi", "reply": "BMW"} and ex[0]["outputs"] == {"expect": ["1"]} and ex[0]["metadata"]["group"] == "ask"
    store = {}
    client = SimpleNamespace(has_dataset=lambda dataset_name: dataset_name in store, read_dataset=lambda dataset_name: SimpleNamespace(id=dataset_name),
                             create_dataset=lambda t, description: store.setdefault(t, []) or SimpleNamespace(id=t),
                             list_examples=lambda dataset_id: [SimpleNamespace(id=e["id"]) for e in store[dataset_id]],
                             create_examples=lambda dataset_id, examples: store[dataset_id].extend(examples))
    assert send(client, title, ex[:1]) == 1 and send(client, title, ex) == 1 and send(client, title, ex) == 0
    f.write_text("- {id: ask-01, task: Changed}\n")
    assert dataset("agent/t", f)[0] != title
