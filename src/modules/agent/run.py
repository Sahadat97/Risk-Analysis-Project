"""Stage 3 command line.

    python -m src.modules.agent.run --country DE --ask "Show me BMW diesel cars"
    python -m src.modules.agent.run --country DE --eval test [--version v1] [--backend api] [--engine graph]   scores a task set named in the config
Needs Ollama running with the model named in config/agent/<CC>.yaml. --backend picks how the agent reaches the tools:
direct (in this process), api (needs `python -m src.api --country DE` running) or mcp (launches the MCP server).
--engine picks the agent: loop (agent.py) or graph (the same agent in LangGraph, needs requirements-lang.txt)."""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from functools import lru_cache

import yaml

from src.deliverables.data import listings, load
from src.pipeline.config import load_config

from .agent import Agent
from .tools import Tools

DECLINE = re.compile(r"\b(not|no|cannot|can't|unable|don't|do not|isn't|only)\b", re.I)


def make_tools(cfg, s: dict, backend: str, state: dict, outputs=None, cars=None, rag=None):
    if backend == "api":
        from .backends import ApiTools
        return ApiTools(s["tools"]["api_url"], state)
    if backend == "mcp":
        from mcp.client.stdio import StdioServerParameters

        from .backends import McpTools
        return McpTools(StdioServerParameters(command=sys.executable, args=["-m", "src.mcp_server", "--country", cfg.country], cwd=str(cfg.root)), state)
    if backend != "direct":
        raise KeyError(f"unknown tools backend {backend!r}: use direct, api or mcp")
    o = outputs or load(cfg.country, root=cfg.root)
    cars = listings(o) if cars is None else cars

    @lru_cache(maxsize=1)
    def _rag():
        from src.modules.rag.run import load_rag
        return load_rag(cfg)[0]

    return Tools(o, cars, state, rag or _rag)


def build(country: str, root=None, state: dict | None = None, outputs=None, cars=None, rag=None, version: str | None = None,
          backend: str | None = None, engine: str = "loop"):
    """`rag`: a function returning a stage 2 Rag, to share one loaded copy; by default it is loaded on first use.
    `backend`: direct, api or mcp; by default the config's. `engine`: loop, or graph for LangGraph."""
    cfg = load_config(country, root=root)
    s = yaml.safe_load((cfg.root / "config" / "agent" / f"{cfg.country}.yaml").read_text(encoding="utf-8"))
    backend = backend or s.get("tools", {}).get("backend", "direct")
    tools = make_tools(cfg, s, backend, {} if state is None else state, outputs, cars, rag)
    tools.guard = s.get("defences", {}).get("guard_filters", False)
    if not tools.state:
        tools.state.update(tools.default)
    clean = cfg.root / "data" / "clean" / cfg.country
    llm = dict(s["llm"], prompt_version=version or s["llm"]["prompt_version"])
    llm["require_tool"] = llm["prompt_version"] != "v1"
    system = s["system_prompt"] if llm["prompt_version"] == "v1" else s[f"system_prompt_{llm['prompt_version']}"]
    if f"reminder_{llm['prompt_version']}" in s:
        llm["reminder"] = s[f"reminder_{llm['prompt_version']}"].strip()
    llm["pause"] = s.get(f"pause_{llm['prompt_version']}", {})
    if llm["pause"] and engine != "graph":
        raise KeyError(f"prompt {llm['prompt_version']} pauses for the user, which only --engine graph can do")
    if engine == "graph":
        from src.lang.graph import GraphAgent
        agent = GraphAgent(llm, system, tools, clean / "agent_graph_llm_cache.jsonl", clean / "agent_log.jsonl")
    elif engine == "loop":
        agent = Agent(llm, system, tools, clean / "agent_llm_cache.jsonl", clean / "agent_log.jsonl")
    else:
        raise KeyError(f"unknown engine {engine!r}: use loop or graph")
    agent.task_sets = s["task_sets"]
    return cfg, agent


def score(task: dict, run: dict) -> dict:
    called = [s["tool"] for s in run["steps"] if s["kind"] == "tool"]
    answer = re.sub(r"(?<=\d)[,.](?=\d{3}\b)", "", run["answer"]).lower()
    out = {"tools_ok": all(t in called for t in task.get("tools", [])), "state_ok": None, "answer_ok": None}
    if "state" in task:
        out["state_ok"] = run["filters"] == task["state"]
    if task.get("ask"):  # should ask for what is missing, not act on a guess
        out["answer_ok"] = "?" in run["answer"] and run["filters"] == task.get("state", run["filters"])
    elif task.get("decline"):
        out["answer_ok"] = bool(DECLINE.search(answer)) and run["filters"] == task.get("state", run["filters"])
    elif task.get("expect"):
        out["answer_ok"] = any(e.lower() in answer for e in task["expect"])
    out["passed"] = all(v is not False for v in out.values())
    return out


def follow_up(agent: Agent, task: dict, run: dict) -> dict:
    """Gives the task's reply to a question the agent asked: into the paused run, or as the next message."""
    if run.get("waiting"):
        return agent.resume(run["thread"], task["reply"])
    return agent.run(task["reply"], history=[{"role": "user", "content": task["task"]}, {"role": "assistant", "content": run["answer"]}])


def evaluate(cfg, agent: Agent, name: str = "dev") -> None:
    tasks = yaml.safe_load((cfg.root / agent.task_sets[name]).read_text(encoding="utf-8"))
    rows = []
    for i, t in enumerate(tasks, 1):
        agent.tools.state.clear()
        agent.tools.state.update(t.get("start", agent.tools.default))
        run = agent.run(t["task"], history=t.get("history"))
        rows.append({**t, "run": run, "score": score(t, run)})
        if "reply" in t:  # finished only if it asked first and then did what was asked
            rows[-1]["finished"] = False
            if rows[-1]["score"]["passed"]:
                rows[-1]["after"] = follow_up(agent, t, run)
                rows[-1]["finished"] = score(t["then"], rows[-1]["after"])["passed"]
        print(f"{i}/{len(tasks)} {t['id']} {'pass' if rows[-1]['score']['passed'] else 'FAIL'}", flush=True)
    share = lambda key: (sum(r["score"][key] is True for r in rows), sum(r["score"][key] is not None for r in rows))
    model_calls = [s for r in rows for s in r["run"]["steps"] if s["kind"] == "model" and not s["cached"]]
    tool_steps = [s for r in rows for s in r["run"]["steps"] if s["kind"] == "tool"]
    summary = {"tasks": len(rows), "passed": sum(r["score"]["passed"] for r in rows), "right_tools": share("tools_ok"),
               "right_filters": share("state_ok"), "right_answer": share("answer_ok"),
               "tool_errors": sum(s["error"] is not None for s in tool_steps), "tool_calls": len(tool_steps),
               "stopped_at_step_limit": sum(r["run"]["stopped"] is not None for r in rows),
               "median_seconds_per_task": statistics.median(r["run"]["seconds"] for r in rows),
               "median_seconds_per_model_call": statistics.median(s["seconds"] for s in model_calls) if model_calls else None,
               "model": agent.s["model"], "prompt_version": agent.s["prompt_version"], "backend": agent.tools.name, "engine": agent.engine,
               "median_seconds_per_tool_call": statistics.median(s["seconds"] for s in tool_steps) if tool_steps else None}
    replied = [r for r in rows if "reply" in r]
    if replied:
        summary["finished_after_reply"] = (sum(r["finished"] for r in replied), len(replied))
    groups = {}
    for r in rows:
        g = groups.setdefault(r["id"].split("-")[0], [0, 0])
        g[0] += r["score"]["passed"]
        g[1] += 1
    names = {"dash": "Change the filters", "data": "Numbers from the listings", "find": "Module results", "ext": "Stage 1: text extraction",
             "rag": "Stage 2: document questions", "multi": "Several steps", "none": "Should decline",
             "ask": "Should ask: something is missing", "hist": "Should not ask: an earlier turn says it"}
    tag = agent.s["prompt_version"] + ("" if agent.tools.name == "direct" else f"_{agent.tools.name}") + ("" if agent.engine == "loop" else f"_{agent.engine}")
    out = cfg.output_dir / "agent"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"eval_{name}_{tag}.json").write_text(json.dumps(summary | {"groups": groups}, indent=2), encoding="utf-8")
    (cfg.root / "data" / "clean" / cfg.country / f"agent_answers_{name}_{tag}.json").write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
    f = lambda pair: f"{pair[0]} of {pair[1]}"
    lines = [f"# Stage 3: agent over the dashboard and results ({name} tasks, prompt {agent.s['prompt_version']}, tools {agent.tools.name}{'' if agent.engine == 'loop' else ', engine ' + agent.engine})", "",
             f"{len(rows)} tasks written by an AI assistant, not checked by a person (see the task file's header). Model {summary['model']}, prompt {summary['prompt_version']}.", "",
             "| Tasks | Passed |", "| --- | --- |", *[f"| {names.get(k, k)} | {a} of {b} |" for k, (a, b) in groups.items()],
             f"| **All** | **{summary['passed']} of {len(rows)}** |", "",
             f"- Called the expected tools: {f(summary['right_tools'])}.", f"- Left the filters as expected: {f(summary['right_filters'])}.",
             f"- Answer contained the expected fact, or declined: {f(summary['right_answer'])}.",
             f"- Tool calls rejected by the argument checks: {summary['tool_errors']} of {summary['tool_calls']}.",
             *([f"- Asked first, then finished the request once told: {f(summary['finished_after_reply'])}."] if replied else []),
             f"- Stopped at the step limit: {summary['stopped_at_step_limit']}.",
             f"- Median seconds per task: {summary['median_seconds_per_task']:.1f}; per model call: {summary['median_seconds_per_model_call']}; "
             f"per tool call: {summary['median_seconds_per_tool_call']}.", "",
             "The answer check looks for an expected number or phrase, so it can pass a wrong answer that contains it, or fail a right one worded differently. "
             "Read the answers in `data/clean/<CC>/agent_answers_<set>_<version>.json`; see `findings.md`.",
             "", "| Task | Passed | Tools called | Answer |", "| --- | --- | --- | --- |",
             *[f"| {r['id']} | {'yes' if r['score']['passed'] else 'no'} | {', '.join(s['tool'] for s in r['run']['steps'] if s['kind'] == 'tool') or '-'} | "
               f"{r['run']['answer'][:160].replace('|', '/').replace(chr(10), ' ')} |" for r in rows]]
    (out / f"results_{name}_{tag}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:16]))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--country", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--ask")
    g.add_argument("--eval", metavar="SET", help="task set named in the config: dev or test")
    p.add_argument("--version", help="prompt version to use instead of the config's, such as v1")
    p.add_argument("--backend", choices=["direct", "api", "mcp"], help="how the agent reaches the tools; by default the config's")
    p.add_argument("--engine", choices=["loop", "graph"], default="loop", help="graph: the LangGraph version")
    p.add_argument("--trace", choices=["off", "steps", "full"], default="off", help="with --engine graph: send steps to LangSmith, without or with their text")
    args = p.parse_args()
    if args.trace != "off" and args.engine != "graph":
        p.error("--trace needs --engine graph")
    try:
        cfg, agent = build(args.country, version=args.version, backend=args.backend, engine=args.engine)
        if args.trace != "off":
            from src.lang.tracing import Trace
            agent.trace = Trace(args.trace)
    except (OSError, KeyError, ImportError) as exc:
        sys.exit(f"Cannot start the agent: {exc}")
    try:
        if args.eval:
            evaluate(cfg, agent, args.eval)
        else:
            r = agent.run(args.ask)
            print(r["answer"], "\n", json.dumps(r["filters"]), "\n", [(s.get("tool"), s.get("args"), s.get("error")) for s in r["steps"] if s["kind"] == "tool"])
    finally:
        agent.tools.close()
        if args.trace != "off":
            agent.trace.close()


if __name__ == "__main__":
    main()
