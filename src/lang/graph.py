"""The agent as a LangGraph graph. Same rules as `Agent.run`, with the loop written as nodes and edges:

    model -> tools   -> model ...    the model asked for tools
    model -> remind  -> model        it answered without looking anything up (prompt v2 and later, once per question)
    model -> finish                  it answered
    tools or remind  -> stop         the step limit is reached

Prompt v4 adds two pauses, which the plain loop cannot do:

    model -> ask     -> model        it asked the user something before using any tool; the run waits for the reply
    finish -> approve                it suggests new filters; they take effect only if the user says yes

A paused run is saved under its thread name. `resume` continues it, also from another process if the checkpointer writes
to disk. A new question on the same thread continues the conversation; a pause left open is dropped, and nothing is applied.

Without pauses it returns the same run record as `Agent`, so the same code scores and compares the two."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage, convert_to_messages
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt

from src.modules.agent.agent import LOOK_FIRST, STOPPED, Agent

from .adapters import chat_model, make_tools
from .tracing import Trace

NOT_APPLIED = "I left the filters as they were."
KEEP_TURNS = 4  # earlier messages the model still sees, as in the dashboard; more could push the prompt out of its window


def log_steps(old: list[dict], new: list[dict] | None) -> list[dict]:
    """Adds to this question's log; None starts a new one."""
    return [] if new is None else (old or []) + new


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]  # the whole conversation, without the system prompt
    turn: int                    # where the current question starts in `messages`
    steps: Annotated[list[dict], log_steps]  # one entry per model call, tool call, reminder and pause of this question
    filters: dict                # the dashboard's filters
    proposal: dict | None        # filters suggested but not applied
    answer: str
    stopped: str | None


def plain(message: AnyMessage) -> dict:
    """What the model reads of a message, without ids that change from run to run."""
    out = {"role": {"human": "user", "ai": "assistant"}.get(message.type, message.type), "content": message.content}
    if getattr(message, "tool_calls", None):
        out["tool_calls"] = [{"name": c["name"], "args": c["args"]} for c in message.tool_calls]
    return out


def is_talk(message: AnyMessage) -> bool:
    """Said by the user or to the user: not a tool call, tool result or reminder."""
    return message.type in ("human", "ai") and not getattr(message, "tool_calls", None) and not message.additional_kwargs.get("inner")


def count(state: State, kind: str) -> int:
    return sum(s["kind"] == kind for s in state["steps"])


def sqlite_saver(path: Path) -> SqliteSaver:
    """Conversations on disk, so they survive a restart."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return SqliteSaver(sqlite3.connect(path, check_same_thread=False))


class GraphAgent(Agent):
    engine = "graph"

    def __init__(self, settings: dict, system: str, tools, cache: Path, log: Path | None = None, model=None, saver=None):
        """`model`: anything with `invoke(messages)` that returns an AIMessage; by default the Ollama model with the tools.
        `saver`: a LangGraph checkpointer; by default conversations last as long as this object."""
        super().__init__(settings, system, tools, cache, log)
        self.pause = settings.get("pause") or {}
        self.trace = Trace()  # off; the command line can set another
        self.by_name = {t.name: t for t in make_tools(tools)}
        self.model = model or chat_model(settings).bind_tools(list(self.by_name.values()))
        self.graph = self._build(saver or InMemorySaver())

    def _build(self, saver):
        g = StateGraph(State)
        g.add_node("model", self._model)
        g.add_node("tools", self._tools)
        g.add_node("remind", self._remind)
        g.add_node("ask", self._ask)
        g.add_node("finish", self._finish)
        g.add_node("approve", self._approve)
        g.add_node("stop", lambda state: {"answer": STOPPED, "stopped": "step limit"})
        g.add_edge(START, "model")
        g.add_conditional_edges("model", self._after_model, ["tools", "remind", "ask", "finish"])
        for node in ("tools", "remind", "ask"):
            g.add_conditional_edges(node, self._within_limit, ["model", "stop"])
        g.add_conditional_edges("finish", self._after_finish, ["approve", END])
        g.add_edge("approve", END)
        g.add_edge("stop", END)
        return g.compile(name="fleetrisk_agent", checkpointer=saver)

    def save_chats(self, path: Path) -> None:
        """Keep conversations in a file from now on, so they survive a restart."""
        self.graph = self._build(sqlite_saver(path))

    # ---- edges ------------------------------------------------------------------------------------------------------
    def _after_model(self, state: State) -> str:
        reply = state["messages"][-1]
        if reply.tool_calls:
            return "tools"
        if count(state, "tool"):
            return "finish"
        if self.pause.get("ask") and "?" in reply.content and not count(state, "reminder"):
            return "ask"
        return "remind" if self.s.get("require_tool") and not count(state, "reminder") else "finish"

    def _within_limit(self, state: State) -> str:
        return "model" if count(state, "model") < self.s["max_steps"] else "stop"

    def _after_finish(self, state: State) -> str:
        return "approve" if self.pause.get("approve") and state["proposal"] not in (None, state["filters"]) else END

    # ---- nodes ------------------------------------------------------------------------------------------------------
    def _view(self, state: State) -> list[AnyMessage]:
        """What the model is sent: the prompt, the last few things said, and everything of the current question."""
        earlier = [m for m in state["messages"][: state["turn"]] if is_talk(m)][-KEEP_TURNS:]
        return [SystemMessage(self.system), *earlier, *state["messages"][state["turn"]:]]

    def _model(self, state: State) -> dict:
        messages = self._view(state)
        key = hashlib.sha256(json.dumps([self.s["model"], self.s["prompt_version"], self.s["num_ctx"], [plain(m) for m in messages],
                                         self.tools.specs()]).encode()).hexdigest()[:24]
        start, cached = time.time(), key in self.cache
        if cached:
            reply = AIMessage(**self.cache[key])
        else:
            reply = self.model.invoke(messages)
            reply = AIMessage(content=reply.content, tool_calls=reply.tool_calls)
            self.cache[key] = {"content": reply.content, "tool_calls": reply.tool_calls}
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            with self.cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "message": self.cache[key]}) + "\n")
        return {"messages": [reply], "steps": [{"kind": "model", "seconds": 0.0 if cached else round(time.time() - start, 2), "cached": cached,
                                                "tool_calls": len(reply.tool_calls)}]}

    def _tools(self, state: State) -> dict:
        self._set_filters(state["filters"], state["proposal"])  # after a restart the backend knows only its defaults
        seen = {json.dumps([s["tool"], s["args"]], sort_keys=True) for s in state["steps"] if s["kind"] == "tool"}
        # what the filter guard needs: the user's own words for this question, and whether documents have been searched
        replies = [s["reply"] for s in state["steps"] if s["kind"] == "asked"]
        self.tools.question = " ".join([str(state["messages"][state["turn"]].content), *replies])
        self.tools.read_documents = any(s["kind"] == "tool" and s["tool"] == "ask_documents" for s in state["steps"])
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
        return {"messages": messages, "steps": steps, "proposal": self.tools.proposal}

    def _remind(self, state: State) -> dict:
        # the skipped answer and the reminder are not part of what was said to the user
        skipped = state["messages"][-1]
        return {"messages": [skipped.model_copy(update={"additional_kwargs": {"inner": True}}),
                             HumanMessage(self.s.get("reminder") or LOOK_FIRST, additional_kwargs={"inner": True})],
                "steps": [{"kind": "reminder"}]}

    def _ask(self, state: State) -> dict:
        reply = interrupt({"kind": "question", "text": state["messages"][-1].content.strip()})
        return {"messages": [HumanMessage(str(reply))], "steps": [{"kind": "asked", "reply": str(reply)}]}

    def _finish(self, state: State) -> dict:
        return {"answer": state["messages"][-1].content.strip() or STOPPED, "stopped": None}

    def _approve(self, state: State) -> dict:
        yes = interrupt({"kind": "approval", "text": state["answer"], "filters": state["proposal"]}) is True
        step = {"steps": [{"kind": "approval", "approved": yes}], "proposal": None}
        if yes:
            return {**step, "filters": state["proposal"]}
        return {**step, "answer": NOT_APPLIED, "messages": [AIMessage(NOT_APPLIED)]}

    # -----------------------------------------------------------------------------------------------------------------
    def _set_filters(self, filters: dict, proposal: dict | None) -> None:
        if self.tools.state != filters:
            self.tools.state.clear()
            self.tools.state.update(filters)
        self.tools.proposal = proposal

    def _config(self, thread: str) -> dict:
        # each model call is followed by at most one other node, and a run ends with finish and approve
        return {"configurable": {"thread_id": thread}, "recursion_limit": 2 * self.s["max_steps"] + 4}

    def waiting(self, thread: str) -> dict | None:
        """What a paused conversation waits for: {kind: question, text} or {kind: approval, text, filters}."""
        pauses = self.graph.get_state(self._config(thread)).interrupts
        return pauses[0].value if pauses else None

    def run(self, question: str, history: list[dict] | None = None, thread: str | None = None) -> dict:
        """`thread`: a conversation's name; its earlier messages and filters are used. Without one, a new conversation starts
        from `history` and the backend's filters."""
        thread = thread or uuid.uuid4().hex
        old = self.graph.get_state(self._config(thread)).values
        earlier = [] if old else convert_to_messages(history or [])
        first = {"messages": [*earlier, HumanMessage(question)], "turn": len(old.get("messages", [])) + len(earlier), "steps": None,
                 "filters": old.get("filters") or dict(self.tools.state), "proposal": None, "answer": "", "stopped": None}
        return self._go(first, thread, question)

    def resume(self, thread: str, reply) -> dict:
        """Continues a paused run: the user's words for a question, True or False for an approval."""
        waiting = self.waiting(thread)
        if waiting is None:
            raise ValueError(f"nothing is waiting in conversation {thread!r}")
        if waiting["kind"] == "approval" and not isinstance(reply, bool):
            raise ValueError("an approval needs True or False")
        return self._go(Command(resume=reply), thread, None)

    def _go(self, given, thread: str, question: str | None) -> dict:
        start = time.time()
        with self.trace.scope(engine=self.engine, prompt_version=self.s["prompt_version"]):
            end = self.graph.invoke(given, self._config(thread))
        self._set_filters(end["filters"], end["proposal"])
        waiting = self.waiting(thread)
        if question is None:
            question = end["messages"][end["turn"]].content
        answer = waiting["text"] if waiting else end["answer"]
        run = self._record(question, answer, end["stopped"], end["steps"], start)
        return {**run, "thread": thread, "waiting": waiting}
