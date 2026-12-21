"""Read-only HTTP API over the shared tools in `src/tools`.

    POST /tools/<name>   run one tool; the JSON body holds its arguments
    GET  /tools          tool definitions, in the same JSON-schema form the agent sends to the model
    GET  /health         is it up, and is the document search loaded

Errors follow one contract:
    422  bad input:  {"error": "...", "missing_fields": [...], "invalid_fields": [...]}
    503  the server cannot answer now (document search not loaded or its model down, a stage not run yet)
The server keeps no state: set_dashboard takes the current filters in `current` and returns new ones."""
from __future__ import annotations

import json
import time
from contextlib import asynccontextmanager
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from src.tools import TOOLS, ToolContext, ToolError, specs
from src.tools import core
from src.tools.models import Filters, SetDashboardArgs


class SetDashboardRequest(SetDashboardArgs):
    """set_dashboard's arguments plus the filters the caller shows now; without them it starts from the defaults."""
    current: Filters | None = None


class Health(BaseModel):
    status: str
    tools: list[str]
    document_search_loaded: bool
    listings: int


def _schema(model: type[BaseModel]) -> dict:
    """Request schema for the docs; nested models point at the response schemas FastAPI already lists."""
    schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
    schema.pop("$defs", None)
    return schema


def _error(status: int, message: str, missing=(), invalid=()) -> JSONResponse:
    return JSONResponse({"error": message, "missing_fields": list(missing), "invalid_fields": list(invalid)}, status_code=status)


def create_app(make_context: Callable[[], ToolContext]) -> FastAPI:
    """`make_context` runs once, at start-up, so the listings and the search index are loaded once, not per request."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.ctx = make_context()
        yield

    app = FastAPI(title="FleetRisk Lab tools", version="1.0", lifespan=lifespan,
                  description="Read-only access to the FleetRisk Lab results and listings. Public data only.")

    @app.get("/health", response_model=Health)
    def health(request: Request):
        ctx: ToolContext = request.app.state.ctx
        loaded = bool(ctx.rag and getattr(ctx.rag, "cache_info", None) and ctx.rag.cache_info().currsize)
        return Health(status="ok", tools=list(TOOLS), document_search_loaded=loaded, listings=len(ctx.cars))

    @app.get("/tools")
    def tool_specs(request: Request) -> list[dict]:
        return specs(request.app.state.ctx)

    def add_route(name: str):
        tool = TOOLS[name]
        body = SetDashboardRequest if name == "set_dashboard" else tool.args

        async def handler(request: Request):
            try:
                args = json.loads(await request.body() or b"{}")
            except ValueError:
                return _error(422, "the body is not valid JSON", invalid=["body"])
            if not isinstance(args, dict):
                return _error(422, "the body must be a JSON object of arguments", invalid=["body"])
            current = args.pop("current", None) if name == "set_dashboard" else None
            start = time.time()
            try:
                if current is not None:
                    current = Filters.model_validate(current).model_dump()
                out = core.run(request.app.state.ctx, name, args, current=current)
            except ToolError as exc:
                if exc.missing_fields or exc.invalid_fields:
                    return _error(422, str(exc), exc.missing_fields, exc.invalid_fields)
                return _error(503, str(exc))
            except ValueError as exc:  # a bad `current`
                return _error(422, f"current: {exc}", invalid=["current"])
            except (OSError, ConnectionError) as exc:  # the document search's local model is down
                return _error(503, f"{name} cannot run now: {exc}")
            return JSONResponse(core.json_safe(out.model_dump(exclude_none=True)), headers={"X-Tool-Seconds": f"{time.time() - start:.3f}"})

        app.add_api_route(f"/tools/{name}", handler, methods=["POST"], name=name, summary=tool.description,
                          response_model=tool.out, response_model_exclude_none=True,
                          responses={422: {"description": "missing_fields and invalid_fields name the bad input"},
                                     503: {"description": "cannot answer now"}},
                          openapi_extra={"requestBody": {"required": False, "content": {"application/json": {"schema": _schema(body)}}}})

    for name in TOOLS:
        add_route(name)
    return app
