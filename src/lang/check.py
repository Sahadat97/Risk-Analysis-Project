"""Checks on real data that the LangChain wrappers change nothing.

    python -m src.lang.check --country DE --part tools [--backend mcp]
    python -m src.lang.check --country DE --part search [--all]
    python -m src.lang.check --country DE --part model
    python -m src.lang.check --country DE --part graph
The parts are independent, so they can run at the same time. All need Ollama running.
tools: replays every tool call the agent has made in its recorded runs, directly and wrapped.
search: runs every stage 2 question directly and through the retriever. Re-ranking takes about 20 seconds for a question
        without a saved reply, so it covers 10 evenly spaced questions; --all covers every one.
model: sends each test task to the model through LangChain and compares with the agent's own reply, saved or new.
graph: replays the agent's saved model replies through the LangGraph version and compares every message sent and the whole
       run record. This tests the graph's rules, not the model."""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import yaml
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableLambda

from src.modules.agent.run import build
from src.modules.rag.run import load_rag
from src.pipeline.config import load_config

from .adapters import RagRetriever, chat_model, make_tools
from .graph import GraphAgent, plain


def recorded_calls(folder) -> list[tuple[str, dict]]:
    out = {}
    for path in sorted(folder.glob("agent_answers_*.json")):
        text = path.read_text(encoding="utf-8")
        stack = [json.loads(text)]
        while stack:
            x = stack.pop()
            if isinstance(x, dict) and x.get("kind") == "tool":
                out[json.dumps([x["tool"], x["args"]], sort_keys=True)] = (x["tool"], x["args"])
            elif isinstance(x, (dict, list)):
                stack += x.values() if isinstance(x, dict) else x
    return [out[k] for k in sorted(out)]


def check_tools(backend, calls) -> list[str]:
    tools, bad = {t.name: t for t in make_tools(backend)}, []
    for name, args in calls:
        backend.proposal = None
        text, error = backend.call(name, args)
        proposal, backend.proposal = backend.proposal, None
        m = tools[name].invoke({"type": "tool_call", "id": "1", "name": name, "args": args})
        if (m.content, m.status, backend.proposal) != (text, "error" if error else "success", proposal):
            bad.append(f"{name} {args}")
    backend.proposal = None
    return bad


def check_search(rag, questions, rerank: bool) -> list[str]:
    bad = []
    for q in questions:
        rows = rag.candidates(q, rag.embedder.query(q))
        want = rag.rerank(q, rows) if rerank else rows
        got = RagRetriever(rag=rag, rerank=rerank).invoke(q)
        if [(d.id, d.page_content) for d in got] != [(rag.ids[i], rag.texts[i]) for i in want]:
            bad.append(q)
    return bad


def check_model(agent, tasks) -> list[str]:
    """Compares the first reply: its text and the tools it asks for."""
    model, specs, bad = chat_model(agent.s).bind_tools(make_tools(agent.tools)), agent.tools.specs(), []
    for t in tasks:
        own = agent._chat([{"role": "system", "content": agent.system}, {"role": "user", "content": t}], specs)[0]
        lang = model.invoke([SystemMessage(agent.system), HumanMessage(t)])
        a = (own.get("content") or "", [(c["function"]["name"], c["function"]["arguments"]) for c in own.get("tool_calls") or []])
        b = (lang.content, [(c["name"], c["args"]) for c in lang.tool_calls])
        if a != b:
            bad.append(f"{t}\n    own:       {a}\n    langchain: {b}")
    return bad


def as_ai(message: dict) -> AIMessage:
    calls = [{"name": c["function"]["name"], "args": c["function"].get("arguments") or {}, "id": str(i)}
             for i, c in enumerate(message.get("tool_calls") or [])]
    return AIMessage(message.get("content") or "", tool_calls=calls)


def as_plain(message: dict) -> dict:
    return plain(as_ai(message)) if message["role"] == "assistant" else {k: message[k] for k in ("role", "content")}


def outcome(run: dict) -> dict:
    """A run record without timings, the engine's name and the graph's own fields."""
    return {**{k: v for k, v in run.items() if k not in ("seconds", "engine", "thread", "waiting")},
            "steps": [{k: v for k, v in s.items() if k not in ("seconds", "cached")} for s in run["steps"]]}


def replay(agent, question: str, history=None) -> tuple[dict, dict, bool]:
    """Runs the loop agent, then the graph with the same model replies. Returns both records and whether the model was sent the same messages."""
    sent, replies, got, chat = [], [], [], agent._chat

    def listen(messages, specs):
        sent.append([as_plain(m) for m in messages])
        out = chat(messages, specs)
        replies.append(out[0])
        return out

    def script(messages):
        got.append([plain(m) for m in messages])
        return as_ai(replies[len(got) - 1])

    agent._chat = listen
    try:
        own = agent.run(question, history=history)
    finally:
        del agent._chat
    with tempfile.TemporaryDirectory() as d:
        graph = GraphAgent(agent.s, agent.system, agent.tools, Path(d) / "cache.jsonl", model=RunnableLambda(script)).run(question, history=history)
    return own, graph, sent == got


def check_graph(country: str, runs=(("dev", "v1"), ("dev", "v2"), ("test", "v1"), ("test", "v2"), ("test2", "v2"), ("test2", "v3"))) -> tuple[int, list[str]]:
    n, bad, live, shared = 0, [], 0, {}
    for name, version in runs:
        cfg, agent = build(country, version=version, backend="direct", **shared)
        shared = {"outputs": agent.tools.ctx.outputs, "cars": agent.tools.ctx.cars, "rag": agent.tools.ctx.rag}
        agent.log = None
        for t in yaml.safe_load((cfg.root / agent.task_sets[name]).read_text(encoding="utf-8")):
            agent.tools.state.clear()
            agent.tools.state.update(t.get("start", agent.tools.default))
            own, graph, same_messages = replay(agent, t["task"], t.get("history"))
            live += sum(s["kind"] == "model" and not s["cached"] for s in own["steps"])
            n += 1
            if outcome(own) != outcome(graph) or not same_messages:
                bad.append(f"{name} {version} {t['id']} (same messages: {same_messages})\n    loop:  {outcome(own)}\n    graph: {outcome(graph)}")
    print(f"model replies that were not saved and had to be asked for: {live}")
    return n, bad


def report(what: str, n: int, bad: list[str]) -> int:
    print(f"{what}: {n - len(bad)} of {n} identical", flush=True)
    for b in bad:
        print("  different:", b)
    return len(bad)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--country", required=True)
    p.add_argument("--part", required=True, choices=["tools", "search", "model", "graph"])
    p.add_argument("--backend", default="direct", choices=["direct", "api", "mcp"], help="for --part tools")
    p.add_argument("--all", action="store_true", help="for --part search: re-rank every question")
    a = p.parse_args()
    if a.part == "graph":
        n, bad = check_graph(a.country)
        return 1 if report("replayed runs", n, bad) else 0
    if a.part == "search":
        cfg = load_config(a.country)
        rag = load_rag(cfg)[0]
        questions = [q["question"] for f in ("questions.yaml", "questions_test.yaml")
                     for q in yaml.safe_load((cfg.root / "config" / "rag" / f).read_text(encoding="utf-8"))]
        some = questions if a.all else questions[:: max(1, len(questions) // 10)][:10]
        failed = report("searches", len(questions), check_search(rag, questions, rerank=False))
        failed += report("re-ranked searches", len(some), check_search(rag, some, rerank=True))
        return 1 if failed else 0
    cfg, agent = build(a.country, version="v2", backend=a.backend if a.part == "tools" else "direct")
    try:
        if a.part == "tools":
            calls = recorded_calls(cfg.root / "data" / "clean" / cfg.country)
            failed = report(f"tool calls ({a.backend})", len(calls), check_tools(agent.tools, calls))
        else:
            tasks = [t["task"] for t in yaml.safe_load((cfg.root / agent.task_sets["test"]).read_text(encoding="utf-8"))]
            failed = report("first model replies", len(tasks), check_model(agent, tasks))
    finally:
        agent.tools.close()
    return 1 if failed else 0


if __name__ == "__main__":
    from src.lang.tracing import Trace
    with Trace().scope():  # off, whatever the computer's settings say
        raise SystemExit(main())
