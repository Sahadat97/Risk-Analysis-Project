"""The tools, written once. The agent calls them directly; the API and the MCP server call the same functions.

Every tool is read-only: `set_dashboard` works out new filters from the current ones and returns them, and the caller
decides what to do with them. Argument problems raise `ToolError`, which names the missing and invalid fields."""
from __future__ import annotations

import difflib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd
from pydantic import BaseModel, ValidationError

from src.deliverables.data import MODULES, filter_listings

from . import models as m

TOPICS = {**{mod: None for mod in MODULES},
          "listing_text_extraction": "extraction/findings.md",
          "complaint_text_extraction": "extraction/findings_complaints.md",
          "document_questions": "rag/findings.md"}

WATCH_MEANING = ("watch=True: high fault score from US complaints and recalls and low value kept after 36 months. "
                 "A rank between models, not a failure rate.")
DOCS_NOTE = "Checked answer from stage 2. Complaints are unverified owner reports."


class ToolError(ValueError):
    """A problem with the arguments. The message goes back to the model; the field lists go to API clients."""

    def __init__(self, message: str, missing_fields: list[str] | None = None, invalid_fields: list[str] | None = None):
        super().__init__(message)
        self.missing_fields, self.invalid_fields = missing_fields or [], invalid_fields or []

    @classmethod
    def from_validation(cls, exc: ValidationError) -> "ToolError":
        missing, invalid, parts = [], [], []
        for e in exc.errors():
            name = ".".join(str(x) for x in e["loc"][:1]) or "arguments"
            if e["type"] == "missing":
                missing.append(name)
                text = f"missing required argument: {name}"
            elif e["type"] == "extra_forbidden":
                invalid.append(name)
                text = f"unknown argument: {name}"
            else:
                invalid.append(name)
                text = e["msg"].removeprefix("Value error, ")
                text = text if text.startswith("ages") else f"{name}: {text}"
            if text not in parts:
                parts.append(text)
        return cls("; ".join(parts), missing, invalid)


@dataclass
class ToolContext:
    """The data the tools read. `rag` is a function returning a stage 2 `Rag`, called on first use because it is slow."""
    outputs: object
    cars: pd.DataFrame
    rag: Callable | None = None
    makes: list[str] = field(init=False)
    fuels: list[str] = field(init=False)
    top_age: int = field(init=False)
    default: dict = field(init=False)

    def __post_init__(self):
        cars = self.cars
        self.makes = sorted(cars["make"].dropna().unique())
        self.fuels = sorted(f for f in cars["fuel_type"].dropna().unique() if f not in ("other", "unknown"))
        self.top_age = int(cars["age_years"].max()) + 1
        self.default = {"makes": [], "fuel_types": [], "age_min": 0, "age_max": min(10, self.top_age)}


# ---- checks that need the data --------------------------------------------------------------------------------------
def _pick(given: list[str], allowed: list[str], what: str, arg: str) -> list[str]:
    out = []
    for v in given:
        key = v.lower().replace(" ", "-")
        if key not in allowed:
            close = difflib.get_close_matches(key, allowed, n=3)
            raise ToolError(f"{v!r} is not a {what} in the listings." + (f" Close: {', '.join(close)}." if close else ""), invalid_fields=[arg])
        out.append(key)
    return out


def _filters(ctx: ToolContext, a: m.FilterArgs, base: dict) -> m.Filters:
    given = a.model_fields_set
    makes = _pick(a.makes or [], ctx.makes, "make", "makes") if "makes" in given else base["makes"]
    fuels = _pick(a.fuel_types or [], ctx.fuels, "fuel type", "fuel_types") if "fuel_types" in given else base["fuel_types"]
    low = base["age_min"] if a.age_min is None else a.age_min
    high = base["age_max"] if a.age_max is None else a.age_max
    if not 0 <= low < high <= ctx.top_age:
        raise ToolError(f"age range must satisfy 0 <= age_min < age_max <= {ctx.top_age}", invalid_fields=["age_min", "age_max"])
    return m.Filters(makes=makes, fuel_types=fuels, age_min=low, age_max=high)


def _view(ctx: ToolContext, f: m.Filters) -> pd.DataFrame:
    return filter_listings(ctx.cars, f.makes, f.fuel_types, (f.age_min, f.age_max))


# ---- tools ----------------------------------------------------------------------------------------------------------
def set_dashboard(ctx: ToolContext, a: m.SetDashboardArgs, current: dict | None = None) -> m.DashboardOut:
    base = dict(ctx.default) if a.reset or current is None else dict(current)
    f = _filters(ctx, a, base)
    return m.DashboardOut(filters=f, listings_shown=len(_view(ctx, f)))


def listing_stats(ctx: ToolContext, a: m.ListingStatsArgs) -> m.ListingStatsOut:
    f = _filters(ctx, a, {**ctx.default, "age_max": ctx.top_age})
    v = _view(ctx, f)
    out = m.ListingStatsOut(filters=f, listings=len(v), currency=ctx.outputs.cfg.currency)
    if len(v):
        out.median_asking_price = round(float(v["price"].median()))
        out.median_mileage_km = round(float(v["mileage_km"].median()))
    if len(v) < 30:
        out.note = "fewer than 30 listings, so medians are unreliable"
    return out


def watch_list(ctx: ToolContext, a: m.WatchListArgs) -> m.WatchListOut:
    w = ctx.outputs.tables["service_risk/watch_list"]
    if a.make:
        w = w[w["model_key"].str.lower().str.startswith(a.make.lower().replace("-", " "))]
    cols = ["model_key", "powertrain", "defect_score", "retention_36m", "watch"]
    return m.WatchListOut(models=w[cols].round(2).to_dict("records"), meaning=WATCH_MEANING)


def findings(ctx: ToolContext, a: m.FindingsArgs) -> m.FindingsOut:
    if a.topic not in TOPICS:
        raise ToolError(f"topic must be one of {', '.join(TOPICS)}", invalid_fields=["topic"])
    if TOPICS[a.topic] is None:
        intro, items = ctx.outputs.findings[a.topic]
        text = intro + "\n" + "\n".join(f"- {t}: {f} Caveat: {c}" for t, f, c in items)
    else:
        path: Path = ctx.outputs.dir / TOPICS[a.topic]
        if not path.exists():
            raise ToolError(f"{a.topic} has not been run yet")
        text = path.read_text(encoding="utf-8")
    return m.FindingsOut(topic=a.topic, text=text)


def ask_documents(ctx: ToolContext, a: m.AskDocumentsArgs) -> m.AskDocumentsOut:
    if ctx.rag is None:
        raise ToolError("document search is not available here")
    r = ctx.rag().ask(a.question)
    return m.AskDocumentsOut(answer=r["answer"], sources=r["citations"], answered=r["answerable"], note=DOCS_NOTE)


# ---- registry: one entry per tool, used by every front end ----------------------------------------------------------
@dataclass(frozen=True)
class Tool:
    name: str
    args: type[BaseModel]
    out: type[BaseModel]
    run: Callable
    description: str


TOOLS = {t.name: t for t in [
    Tool("set_dashboard", m.SetDashboardArgs, m.DashboardOut, set_dashboard,
         "Change the dashboard filters. Pass only what should change; reset=true restores the defaults first."),
    Tool("listing_stats", m.ListingStatsArgs, m.ListingStatsOut, listing_stats,
         "Number of used-car listings, median asking price and median mileage for a filter. Omitted filters mean all."),
    Tool("watch_list", m.WatchListArgs, m.WatchListOut, watch_list,
         "Car models scored on faults and value kept, and which are on the watch list."),
    Tool("findings", m.FindingsArgs, m.FindingsOut, findings, "The written results of one part of the project."),
    Tool("ask_documents", m.AskDocumentsArgs, m.AskDocumentsOut, ask_documents,
         "Search recalls, owner complaints and reports and return a checked answer with sources. Slow; use for specific recalls or complaints."),
]}

TOPIC_HELP = ("residual_value: price model and value range. service_risk: faults and watch list. insurance: claims and fleet loss. "
              "powertrain: electric versus combustion. listing_text_extraction: language model reading car adverts (stage 1A). "
              "complaint_text_extraction: language model reading complaints (stage 1B). document_questions: question answering over documents (stage 2).")


def parse(name: str, args) -> BaseModel:
    """Checks a tool's arguments; raises ToolError naming the missing and invalid fields."""
    if name not in TOOLS:
        raise ToolError(f"no tool named {name}")
    try:
        return TOOLS[name].args.model_validate(args if args is not None else {})
    except ValidationError as exc:
        raise ToolError.from_validation(exc) from None


def run(ctx: ToolContext, name: str, args, current: dict | None = None) -> BaseModel:
    """Checks the arguments and runs one tool. `current`: the dashboard's filters, used only by set_dashboard."""
    a = parse(name, args)
    return set_dashboard(ctx, a, current) if name == "set_dashboard" else TOOLS[name].run(ctx, a)


def to_json(out: BaseModel) -> str:
    """The text a model reads. Missing numbers show as NaN, as they always have for the agent."""
    return json.dumps(out.model_dump(exclude_none=True), default=str)


def json_safe(value):
    """Strict JSON for API clients: NaN and infinities become null (JSON has no NaN)."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    return value


def specs(ctx: ToolContext) -> list[dict]:
    """Tool definitions in the JSON-schema form Ollama and MCP read, with the makes and fuel types from the data."""
    def tool(name, props, required=()):
        return {"type": "function", "function": {"name": name, "description": TOOLS[name].description,
                "parameters": {"type": "object", "properties": props, "required": list(required)}}}
    lst = lambda d, values: {"type": "array", "items": {"type": "string", "enum": values}, "description": d}
    age = {"age_min": {"type": "integer", "description": "lowest age in years, included"},
           "age_max": {"type": "integer", "description": "age in years the range stops before"}}
    filters = {"makes": lst("car makes; empty list for all", ctx.makes), "fuel_types": lst("fuel types; empty list for all", ctx.fuels), **age}
    return [
        tool("set_dashboard", {**filters, "reset": {"type": "boolean"}}),
        tool("listing_stats", filters),
        tool("watch_list", {"make": {"type": "string", "description": "optional make to narrow the list"}}),
        tool("findings", {"topic": {"type": "string", "enum": list(TOPICS), "description": TOPIC_HELP}}, ["topic"]),
        tool("ask_documents", {"question": {"type": "string"}}, ["question"]),
    ]
