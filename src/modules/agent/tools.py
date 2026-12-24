"""How the agent reaches the tools in `src/tools`: directly, through the HTTP API, or through the MCP server.

All three backends give the model the same tool definitions and the same kind of result text, and they share the
dashboard logic here. The filter state is a dict {makes, fuel_types, age_min, age_max}; ages run from age_min up to,
not including, age_max years. The agent never changes `state`: a set_dashboard call becomes a `proposal`, which later
set_dashboard calls in the same run build on, and which the dashboard shows for the user to apply.

A rejected call gives the model {"error": message} on every backend, so the backends differ only in transport."""
from __future__ import annotations

import json
import re

import pandas as pd

from src.tools import TOOLS, TOPICS, ToolContext, ToolError, run, specs, to_json

__all__ = ["ToolBackend", "Tools", "ToolError", "TOPICS"]

# words with which a user asks for the dashboard to change
ASKS_FOR_CHANGE = re.compile(r"\b(show|filter|set|display|select|dashboard|only|restrict|limit|narrow|switch|compare|change|reset|clear|look at)\b", re.I)
BLOCKED = "the user did not ask to change the dashboard; answer the question without changing it"


class ToolBackend:
    name = "base"

    def __init__(self, state: dict, default: dict):
        self.state, self.default = state, default
        self.proposal: dict | None = None
        self.guard, self.question, self.read_documents = False, "", False

    def start(self, question: str) -> None:
        """Called at the start of each run."""
        self.proposal, self.question, self.read_documents = None, question, False

    @property
    def filters(self) -> dict:
        """The filters if the proposal is applied."""
        return dict(self.proposal if self.proposal is not None else self.state)

    # a backend supplies these two
    def specs(self) -> list[dict]:
        raise NotImplementedError

    def _invoke(self, name: str, args: dict, current: dict | None) -> tuple[str, str | None]:
        """Runs one tool. Returns (result text for the model, None) or (error message, the message)."""
        raise NotImplementedError

    def call(self, name: str, args: dict) -> tuple[str, str | None]:
        """Returns (text for the model, error or None)."""
        if name not in TOOLS:
            return json.dumps({"error": f"no tool named {name}"}), "unknown tool"
        # document text can carry instructions, so after a document search only the user can ask for a filter change
        if self.guard and name == "set_dashboard" and self.read_documents and not ASKS_FOR_CHANGE.search(self.question):
            return json.dumps({"error": BLOCKED}), "blocked after document search"
        self.read_documents |= name == "ask_documents"
        text, error = self._invoke(name, dict(args or {}), self.filters if name == "set_dashboard" else None)
        if error is not None:
            return json.dumps({"error": error}), error
        if name == "set_dashboard":
            self.proposal = json.loads(text)["filters"]
        return text, None

    def close(self) -> None:
        pass


class Tools(ToolBackend):
    """Direct backend: calls the functions in this process."""
    name = "direct"

    def __init__(self, outputs, cars: pd.DataFrame, state: dict, rag=None):
        """`rag` is a function that returns a stage 2 `Rag`, called only when needed because it is slow to load."""
        self.ctx = ToolContext(outputs, cars, rag)
        super().__init__(state, self.ctx.default)
        self.makes, self.fuels, self.top_age = self.ctx.makes, self.ctx.fuels, self.ctx.top_age

    def specs(self) -> list[dict]:
        return specs(self.ctx)

    def _invoke(self, name, args, current):
        try:
            return to_json(run(self.ctx, name, args, current=current)), None
        except ToolError as exc:
            return str(exc), str(exc)

    # direct calls, as dicts (used by tests and scripts)
    def _dict(self, name: str, args: dict) -> dict:
        text, error = self.call(name, args)
        if error:
            raise ToolError(error)
        return json.loads(text)

    def set_dashboard(self, **a) -> dict:
        return self._dict("set_dashboard", a)

    def listing_stats(self, **a) -> dict:
        return self._dict("listing_stats", a)

    def watch_list(self, make=None) -> dict:
        return self._dict("watch_list", {} if make is None else {"make": make})

    def findings(self, topic: str) -> dict:
        return self._dict("findings", {"topic": topic})

    def ask_documents(self, question: str) -> dict:
        return self._dict("ask_documents", {"question": question})
