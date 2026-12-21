import asyncio
import json

from mcp import Client

from src.mcp_server.server import create_server
from src.tools import TOOLS, core, specs
from tests.test_api import context


def talk(tmp_path, steps):
    """Connects an MCP client to the server in-process and runs `steps(client)`."""
    async def go():
        async with Client(create_server(lambda: context(tmp_path))) as client:
            return await steps(client)
    return asyncio.run(go())


def test_lists_the_same_tools_and_schemas_as_the_agent_sees(tmp_path):
    tools = talk(tmp_path, lambda c: c.list_tools()).tools
    assert [t.name for t in tools] == list(TOOLS)
    agent = {s["function"]["name"]: s["function"] for s in specs(context(tmp_path))}
    for t in tools:
        assert t.description == agent[t.name]["description"]
        assert {k: v for k, v in t.input_schema["properties"].items() if k != "current"} == agent[t.name]["parameters"]["properties"]
    assert "current" in tools[0].input_schema["properties"] and tools[0].output_schema


def test_results_match_a_direct_call(tmp_path):
    r = talk(tmp_path, lambda c: c.call_tool("listing_stats", {"makes": ["bmw"]}))
    direct = core.run(context(tmp_path), "listing_stats", {"makes": ["bmw"]})
    assert not r.is_error and r.content[0].text == core.to_json(direct)
    assert r.structured_content["median_asking_price"] == 25000


def test_errors_are_results_the_model_can_read(tmp_path):
    async def steps(c):
        return [await c.call_tool("findings", {"bad": 1}), await c.call_tool("listing_stats", {"makes": ["bwm"]}),
                await c.call_tool("drop_table", {}), await c.call_tool("ask_documents", {"question": "recall?"})]
    missing, wrong, unknown, unavailable = talk(tmp_path, steps)
    body = json.loads(missing.content[0].text)
    assert missing.is_error and body["missing_fields"] == ["topic"] and body["invalid_fields"] == ["bad"]
    assert wrong.is_error and json.loads(wrong.content[0].text)["invalid_fields"] == ["makes"]
    assert unknown.is_error and unavailable.is_error


def test_set_dashboard_is_stateless(tmp_path):
    current = {"makes": ["bmw"], "fuel_types": [], "age_min": 0, "age_max": 5}

    async def steps(c):
        return [await c.call_tool("set_dashboard", {"fuel_types": ["diesel"], "current": current}),
                await c.call_tool("set_dashboard", {"fuel_types": ["diesel"]})]
    proposed, fresh = talk(tmp_path, steps)
    assert proposed.structured_content["filters"] == {**current, "fuel_types": ["diesel"]}
    assert fresh.structured_content["filters"]["makes"] == []


def test_bad_current_and_a_model_that_is_down(tmp_path):
    def down():
        raise ConnectionError("Ollama is not running")

    async def steps(c):
        return [await c.call_tool("set_dashboard", {"current": {"makes": []}}), await c.call_tool("ask_documents", {"question": "recall?"})]

    async def go():
        async with Client(create_server(lambda: context(tmp_path, rag=down))) as c:
            return await steps(c)
    bad, unavailable = asyncio.run(go())
    assert bad.is_error and json.loads(bad.content[0].text)["invalid_fields"] == ["current"]
    assert unavailable.is_error and "Ollama" in json.loads(unavailable.content[0].text)["error"]
