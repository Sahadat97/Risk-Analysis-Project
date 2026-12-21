"""MCP server over the shared tools in `src/tools`: the same functions, descriptions and input schemas the agent uses.

Read-only and stateless like the API. set_dashboard takes the caller's current filters in `current` and returns new
ones; an agent that keeps the filters itself fills `current` and hides it from its model. A bad argument comes back as
a tool result with is_error set and the JSON {"error", "missing_fields", "invalid_fields"}, so a model can correct it."""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Callable

import anyio
import mcp_types as types
from mcp.server.lowlevel import Server

from src.tools import TOOLS, ToolContext, ToolError, specs
from src.tools import core
from src.tools.models import Filters

CURRENT = {"description": "the filters the caller shows now; leave out to start from the defaults",
           **Filters.model_json_schema()}


def tool_list(ctx: ToolContext) -> list[types.Tool]:
    out = []
    for s in specs(ctx):
        f = s["function"]
        schema = json.loads(json.dumps(f["parameters"]))
        if f["name"] == "set_dashboard":
            schema["properties"]["current"] = CURRENT
        out.append(types.Tool(name=f["name"], description=f["description"], input_schema=schema,
                              output_schema=TOOLS[f["name"]].out.model_json_schema()))
    return out


def _error(message: str, missing=(), invalid=()) -> types.CallToolResult:
    body = {"error": message, "missing_fields": list(missing), "invalid_fields": list(invalid)}
    return types.CallToolResult(content=[types.TextContent(text=json.dumps(body))], is_error=True)


def call(ctx: ToolContext, name: str, arguments: dict | None) -> types.CallToolResult:
    if name not in TOOLS:
        return _error(f"no tool named {name}")
    args = dict(arguments or {})
    current = args.pop("current", None) if name == "set_dashboard" else None
    try:
        if current is not None:
            current = Filters.model_validate(current).model_dump()
        out = core.run(ctx, name, args, current=current)
    except ToolError as exc:
        return _error(str(exc), exc.missing_fields, exc.invalid_fields)
    except ValueError as exc:
        return _error(f"current: {exc}", invalid=["current"])
    except (OSError, ConnectionError) as exc:
        return _error(f"{name} cannot run now: {exc}")
    return types.CallToolResult(content=[types.TextContent(text=core.to_json(out))],
                                structured_content=core.json_safe(out.model_dump(exclude_none=True)))


def create_server(make_context: Callable[[], ToolContext]) -> Server:
    """`make_context` runs once, when the server starts, so the listings and the search index are loaded once."""

    @asynccontextmanager
    async def lifespan(_server):
        yield {"ctx": await anyio.to_thread.run_sync(make_context)}

    async def list_tools(rc, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tool_list(rc.lifespan_context["ctx"]))

    async def call_tool(rc, params: types.CallToolRequestParams) -> types.CallToolResult:
        # tools are blocking (pandas, the local model), so they run off the event loop
        return await anyio.to_thread.run_sync(call, rc.lifespan_context["ctx"], params.name, params.arguments)

    return Server("fleetrisk-lab", version="1.0", lifespan=lifespan, on_list_tools=list_tools, on_call_tool=call_tool,
                  instructions="Read-only results and listings of FleetRisk Lab, a risk analytics project on public data. "
                               "Car prices cover one country only, complaints and recalls the US only, insurance one other country.")
