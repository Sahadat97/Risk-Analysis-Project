"""Optional LangSmith tracing of the graphs. LangSmith is a cloud service, so nothing is sent unless a command says so.

    --trace off     (default) sends nothing, even if LANGSMITH_TRACING=true is set on the computer
    --trace steps   sends step names, order, timings, the model's name and whether a step failed; no questions, prompts, answers or documents
    --trace full    also sends the text: questions, prompts, tool results, and owners' complaints when a search finds them

Needs LANGSMITH_API_KEY in the environment. Set LANGSMITH_ENDPOINT too if the account is not in the US region."""
from __future__ import annotations

import os
from contextlib import contextmanager

from langsmith import Client, traceable, tracing_context
from urllib3.util import Retry

MODES = ("off", "steps", "full")
SEND_SECONDS = 20  # tracing must never hold up a command: one try, then the trace is dropped
KEEP = ("id", "trace_id", "parent_run_id", "dotted_order", "name", "run_type", "start_time", "end_time", "session_name", "session_id")
KEEP_METADATA = ("ls_provider", "ls_model_name", "ls_model_type", "ls_temperature", "langgraph_node", "langgraph_step", "engine", "prompt_version")


def _without_text(run: dict) -> dict:
    """`steps`: keeps only fields known to hold no text. A field that a later LangSmith version adds stays here."""
    out = {k: v for k, v in run.items() if k in KEEP}
    metadata = (run.get("extra") or {}).get("metadata") or {}
    out["extra"] = {"metadata": {k: v for k, v in metadata.items() if k in KEEP_METADATA}}
    if run.get("error"):
        out["error"] = "failed (text not sent)"
    return out


class Trace:
    def __init__(self, mode: str = "off", **client):
        """`client`: options for langsmith.Client; tests use them to point at a local server."""
        if mode not in MODES:
            raise KeyError(f"unknown trace mode {mode!r}: use {', '.join(MODES)}")
        self.mode, self.client = mode, None
        self.project = os.environ.get("LANGSMITH_PROJECT") or "fleetrisk-lab"
        if mode == "off":
            return
        if not (client.get("api_key") or os.environ.get("LANGSMITH_API_KEY")):
            raise KeyError("--trace needs LANGSMITH_API_KEY in the environment; see README, section Tracing")
        if mode == "steps":
            client |= {"hide_inputs": True, "hide_outputs": True, "process_buffered_run_ops": lambda runs: [_without_text(r) for r in runs], "run_ops_buffer_size": 1}
        self.client = Client(omit_traced_runtime_info=True, retry_config=Retry(total=0), timeout_ms=(3000, 10000), **client)

    @contextmanager
    def scope(self, **metadata):
        """Everything run inside is traced, or, when off, certain not to be."""
        if self.client is None:
            with tracing_context(enabled=False):
                yield
            return
        with tracing_context(enabled=True, client=self.client, project_name=self.project, metadata=metadata):
            yield

    def watch_model(self, llm) -> None:
        """Shows each stage 2 model call (rerank, answer, verify) as a step of its own."""
        if self.client is None:
            return
        ask = llm.ask
        llm.ask = lambda task, *a: traceable(run_type="llm", name=task)(ask)(task, *a)

    def close(self) -> None:
        """Waits until everything is sent; a short command would otherwise end first. With no answer it gives up after about half a minute."""
        if self.client is not None:
            self.client.close(timeout=SEND_SECONDS)


def add_flag(parser) -> None:
    parser.add_argument("--trace", choices=MODES, default="off", help="LangSmith: steps sends no text, full sends all of it")
