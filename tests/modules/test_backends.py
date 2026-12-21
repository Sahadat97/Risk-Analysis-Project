"""The agent's three tool backends must give the model the same tools and the same result text."""
import json

import numpy as np
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.mcp_server.server import create_server
from src.modules.agent.backends import ApiTools, McpTools
from src.modules.agent.tools import Tools
from tests.test_api import context

CALLS = [("listing_stats", {"makes": "bmw, audi", "age_max": "3"}), ("listing_stats", {"makes": ["tesla"]}),
         ("set_dashboard", {"makes": ["bmw"]}), ("set_dashboard", {"fuel_types": ["diesel"]}),  # builds on the proposal
         ("set_dashboard", {"age_min": 5, "age_max": 2}), ("findings", {"topic": "residual_value"}), ("findings", {"bad": 1}),
         ("watch_list", {"make": "bmw"}), ("ask_documents", {"question": "recall?"}), ("drop_table", {})]


def three(tmp_path, ctx_factory):
    state = lambda: {"makes": [], "fuel_types": [], "age_min": 0, "age_max": 5}
    c = ctx_factory()
    direct = Tools(c.outputs, c.cars, state(), c.rag)
    api_client = TestClient(create_app(ctx_factory)).__enter__()
    return direct, ApiTools("", state(), client=api_client), McpTools(create_server(ctx_factory), state()), api_client


def test_same_tools_same_results(tmp_path):
    direct, api, mcp, client = three(tmp_path, lambda: context(tmp_path))
    try:
        assert direct.specs() == api.specs() == mcp.specs()
        assert direct.default == api.default == mcp.default
        for name, args in CALLS:
            results = [b.call(name, args) for b in (direct, api, mcp)]
            assert results[0] == results[1] == results[2], (name, args, results)
        assert direct.proposal == api.proposal == mcp.proposal == {"makes": ["bmw"], "fuel_types": ["diesel"], "age_min": 0, "age_max": 5}
        assert direct.state["makes"] == api.state["makes"] == mcp.state["makes"] == []
    finally:
        mcp.close(), api.close(), client.__exit__(None, None, None)


def test_a_missing_number_reaches_the_api_as_null(tmp_path):
    """JSON has no NaN: the API sends null, so its text differs from the direct and MCP backends here."""
    def ctx():
        c = context(tmp_path)
        c.outputs.tables["service_risk/watch_list"].loc[0, "retention_36m"] = np.nan
        return c
    direct, api, mcp, client = three(tmp_path, ctx)
    try:
        d, a, m = (b.call("watch_list", {})[0] for b in (direct, api, mcp))
        assert "NaN" in d and d == m and json.loads(a)["models"][0]["retention_36m"] is None
    finally:
        mcp.close(), api.close(), client.__exit__(None, None, None)


def test_a_whole_agent_run_is_the_same_on_every_backend(tmp_path):
    """Same scripted model replies: every backend must send the model the same messages and end with the same run."""
    from src.modules.agent.agent import Agent
    replies = [{"message": {"role": "assistant", "content": "", "tool_calls": [
                   {"function": {"name": "set_dashboard", "arguments": {"makes": ["bmw"]}}},
                   {"function": {"name": "listing_stats", "arguments": {"makes": ["tesla"]}}}]}},
               {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "set_dashboard", "arguments": {"fuel_types": "diesel"}}}]}},
               {"message": {"role": "assistant", "content": "BMW diesel, 1 listing."}}]
    settings = {"ollama_url": "", "model": "m", "prompt_version": "t", "seed": 1, "num_ctx": 100, "max_steps": 4, "max_tool_chars": 2000}
    direct, api, mcp, client = three(tmp_path, lambda: context(tmp_path))
    try:
        runs, sent = [], []
        for i, b in enumerate((direct, api, mcp)):
            bodies = []
            send = lambda body: (bodies.append(body), replies[len(bodies) - 1])[1]
            run = Agent(settings, "sys", b, tmp_path / f"c{i}.jsonl", None, send).run("bmw diesel")
            runs.append({k: v for k, v in run.items() if k != "seconds"} | {"steps": [{k: v for k, v in s.items() if k != "seconds"} for s in run["steps"]]})
            sent.append(bodies)
        assert runs[0] == runs[1] == runs[2] and sent[0] == sent[1] == sent[2]
        assert runs[0]["proposal"] == {"makes": ["bmw"], "fuel_types": ["diesel"], "age_min": 0, "age_max": 5}
        assert [s["error"] for s in runs[0]["steps"] if s["kind"] == "tool"] == [None, "'tesla' is not a make in the listings.", None]
    finally:
        mcp.close(), api.close(), client.__exit__(None, None, None)
