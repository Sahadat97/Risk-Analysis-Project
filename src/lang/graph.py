"""The agent as a LangGraph graph. Same rules as `Agent.run`, with the loop written as nodes and edges:

    model -> tools  -> model ...     the model asked for tools
    model -> remind -> model         it answered without looking anything up (prompt v2 and later, once per question)
    model -> finish                  it answered
    tools or remind -> stop          the step limit is reached

It takes the same settings, prompt and tool backend as `Agent` and returns the same run record, so the two can be scored
and compared by the same code."""
from __future__ import annotations

import hashlib
import json
import operator
import time
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage, convert_to_messages
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from src.modules.agent.agent import LOOK_FIRST, STOPPED, Agent

from .adapters import chat_model, make_tools


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    steps: Annotated[list[dict], operator.add]  # the log: one entry per model call, tool call and reminder
    answer: str
    stopped: str | None


def plain(message: AnyMessage) -> dict:
    """What the model reads of a message, without ids that change from run to run."""
    out = {"role": {"human": "user", "ai": "assistant"}.get(message.type, message.type), "content": message.content}
    if getattr(message, "tool_calls", None):
        out["tool_calls"] = [{"name": c["name"], "args": c["args"]} for c in message.tool_calls]
    return out


def count(state: State, kind: str) -> int:
    return sum(s["kind"] == kind for s in state["steps"])


class GraphAgent(Agent):
    engine = "graph"

    def __init__(self, settings: dict, system: str, tools, cache: Path, log: Path | None = None, model=None):
        """`model`: anything with `invoke(messages)` that returns an AIMessage; by default the Ollama model with the tools."""
        super().__init__(settings, system, tools, cache, log)
        self.by_name = {t.name: t for t in make_tools(tools)}
        self.model = model or chat_model(settings).bind_tools(list(self.by_name.values()))
        self.graph = self._build()

    def _build(self):
        g = StateGraph(State)
        g.add_node("model", self._model)
        g.add_node("tools", self._tools)
        g.add_node("remind", self._remind)
        g.add_node("finish", self._finish)
        g.add_node("stop", lambda state: {"answer": STOPPED, "stopped": "step limit"})
        g.add_edge(START, "model")
        g.add_conditional_edges("model", self._after_model, ["tools", "remind", "finish"])
        g.add_conditional_edges("tools", self._within_limit, ["model", "stop"])
        g.add_conditional_edges("remind", self._within_limit, ["model", "stop"])
        g.add_edge("finish", END)
        g.add_edge("stop", END)
        return g.compile(name="fleetrisk_agent")

    # ---- edges ------------------------------------------------------------------------------------------------------
    def _after_model(self, state: State) -> str:
        if state["messages"][-1].tool_calls:
            return "tools"
        if self.s.get("require_tool") and not count(state, "tool") and not count(state, "reminder"):
            return "remind"
        return "finish"

    def _within_limit(self, state: State) -> str:
        return "model" if count(state, "model") < self.s["max_steps"] else "stop"

    # ---- nodes ------------------------------------------------------------------------------------------------------
    def _model(self, state: State) -> dict:
        key = hashlib.sha256(json.dumps([self.s["model"], self.s["prompt_version"], self.s["num_ctx"], [plain(m) for m in state["messages"]],
                                         self.tools.specs()]).encode()).hexdigest()[:24]
        start, cached = time.time(), key in self.cache
        if cached:
            reply = AIMessage(**self.cache[key])
        else:
            reply = self.model.invoke(state["messages"])
            reply = AIMessage(content=reply.content, tool_calls=reply.tool_calls)
            self.cache[key] = {"content": reply.content, "tool_calls": reply.tool_calls}
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            with self.cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "message": self.cache[key]}) + "\n")
        return {"messages": [reply], "steps": [{"kind": "model", "seconds": 0.0 if cached else round(time.time() - start, 2), "cached": cached,
                                                "tool_calls": len(reply.tool_calls)}]}

    def _tools(self, state: State) -> dict:
        seen = {json.dumps([s["tool"], s["args"]], sort_keys=True) for s in state["steps"] if s["kind"] == "tool"}
        messages, steps = [], []
        for call in state["messages"][-1].tool_calls:
            name, args, start = call["name"], call["args"], time.time()
            sig = json.dumps([name, args], sort_keys=True)
            if sig in seen:
                text, error = json.dumps({"error": "same call already made; use its result"}), "repeated call"
            elif name not in self.by_name:
                text, error = self.tools.call(name, args)
            else:
                m = self.by_name[name].invoke({**call, "type": "tool_call"})
                text, error = m.content, json.loads(m.content)["error"] if m.status == "error" else None
            seen.add(sig)
            steps.append({"kind": "tool", "tool": name, "args": args, "error": error, "seconds": round(time.time() - start, 2)})
            messages.append(ToolMessage(text[: self.s["max_tool_chars"]], tool_call_id=call["id"], name=name, status="error" if error else "success"))
        return {"messages": messages, "steps": steps}

    def _remind(self, state: State) -> dict:
        return {"messages": [HumanMessage(self.s.get("reminder") or LOOK_FIRST)], "steps": [{"kind": "reminder"}]}

    def _finish(self, state: State) -> dict:
        return {"answer": state["messages"][-1].content.strip() or STOPPED, "stopped": None}

    # -----------------------------------------------------------------------------------------------------------------
    def run(self, question: str, history: list[dict] | None = None) -> dict:
        start = time.time()
        self.tools.proposal = None
        first = [SystemMessage(self.system), *convert_to_messages(history or []), HumanMessage(question)]
        # each round is two nodes, plus the last one
        end = self.graph.invoke({"messages": first, "steps": []}, {"recursion_limit": 2 * self.s["max_steps"] + 2})
        return self._record(question, end["answer"], end["stopped"], end["steps"], start)
