"""The agent's tools. Each takes plain arguments from the model, checks them, and returns a short JSON string.

The filter state is a dict {makes, fuel_types, age_min, age_max}; ages follow the dashboard: from age_min up to,
not including, age_max years."""
from __future__ import annotations

import difflib
import json
from pathlib import Path

import pandas as pd

from src.deliverables.data import MODULES, filter_listings

TOPICS = {**{m: None for m in MODULES},
          "listing_text_extraction": "extraction/findings.md",
          "complaint_text_extraction": "extraction/findings_complaints.md",
          "document_questions": "rag/findings.md"}


class ToolError(ValueError):
    """A problem with the model's arguments; the message goes back to the model."""


def as_list(value) -> list[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, str):
        value = [v.strip() for v in value.split(",")]
    return [str(v).strip() for v in value if str(v).strip()]


class Tools:
    def __init__(self, outputs, cars: pd.DataFrame, state: dict, rag=None):
        """`rag` is a function that returns a stage 2 `Rag`, called only when needed because it is slow to load."""
        self.o, self.cars, self.state, self._rag = outputs, cars, state, rag
        self.makes = sorted(cars["make"].dropna().unique())
        self.fuels = sorted(f for f in cars["fuel_type"].dropna().unique() if f not in ("other", "unknown"))
        self.top_age = int(cars["age_years"].max()) + 1
        self.default = {"makes": [], "fuel_types": [], "age_min": 0, "age_max": min(10, self.top_age)}

    # ---- argument checks -------------------------------------------------------------------------------------
    def _pick(self, given, allowed: list[str], what: str) -> list[str]:
        out = []
        for v in as_list(given):
            key = v.lower().replace(" ", "-")
            if key not in allowed:
                close = difflib.get_close_matches(key, allowed, n=3)
                raise ToolError(f"{v!r} is not a {what} in the listings." + (f" Close: {', '.join(close)}." if close else ""))
            out.append(key)
        return out

    def _ages(self, low, high, base: dict) -> tuple[int, int]:
        try:
            low = base["age_min"] if low is None else int(float(low))
            high = base["age_max"] if high is None else int(float(high))
        except (TypeError, ValueError):
            raise ToolError("ages must be whole numbers of years")
        if not 0 <= low < high <= self.top_age:
            raise ToolError(f"age range must satisfy 0 <= age_min < age_max <= {self.top_age}")
        return low, high

    def _filters(self, a: dict, base: dict) -> dict:
        makes = self._pick(a.get("makes"), self.makes, "make") if "makes" in a else base["makes"]
        fuels = self._pick(a.get("fuel_types"), self.fuels, "fuel type") if "fuel_types" in a else base["fuel_types"]
        low, high = self._ages(a.get("age_min"), a.get("age_max"), base)
        return {"makes": makes, "fuel_types": fuels, "age_min": low, "age_max": high}

    # ---- tools -------------------------------------------------------------------------------------------------
    def set_dashboard(self, **a) -> dict:
        new = dict(self.default) if a.pop("reset", False) else dict(self.state)
        new = self._filters(a, new)
        self.state.clear()
        self.state.update(new)
        return {"filters": new, "listings_shown": len(self._view(new))}

    def listing_stats(self, **a) -> dict:
        f = self._filters(a, {**self.default, "age_max": self.top_age})
        v = self._view(f)
        out = {"filters": f, "listings": len(v), "currency": self.o.cfg.currency}
        if len(v):
            out |= {"median_asking_price": round(float(v["price"].median())), "median_mileage_km": round(float(v["mileage_km"].median()))}
        if len(v) < 30:
            out["note"] = "fewer than 30 listings, so medians are unreliable"
        return out

    def watch_list(self, make=None) -> dict:
        w = self.o.tables["service_risk/watch_list"]
        if make:
            w = w[w["model_key"].str.lower().str.startswith(str(make).lower().replace("-", " "))]
        cols = ["model_key", "powertrain", "defect_score", "retention_36m", "watch"]
        return {"models": w[cols].round(2).to_dict("records"),
                "meaning": "watch=True: high fault score from US complaints and recalls and low value kept after 36 months. A rank between models, not a failure rate."}

    def findings(self, topic: str) -> dict:
        if topic not in TOPICS:
            raise ToolError(f"topic must be one of {', '.join(TOPICS)}")
        if TOPICS[topic] is None:
            intro, items = self.o.findings[topic]
            text = intro + "\n" + "\n".join(f"- {t}: {f} Caveat: {c}" for t, f, c in items)
        else:
            path: Path = self.o.dir / TOPICS[topic]
            if not path.exists():
                raise ToolError(f"{topic} has not been run yet")
            text = path.read_text(encoding="utf-8")
        return {"topic": topic, "text": text}

    def ask_documents(self, question: str) -> dict:
        if self._rag is None:
            raise ToolError("document search is not available here")
        r = self._rag().ask(str(question))
        return {"answer": r["answer"], "sources": r["citations"], "answered": r["answerable"],
                "note": "Checked answer from stage 2. Complaints are unverified owner reports."}

    # ---- plumbing ----------------------------------------------------------------------------------------------
    def _view(self, f: dict) -> pd.DataFrame:
        return filter_listings(self.cars, f["makes"], f["fuel_types"], (f["age_min"], f["age_max"]))

    def call(self, name: str, args: dict) -> tuple[str, str | None]:
        """Returns (result as JSON text, error or None)."""
        fn = getattr(self, name, None) if name in {s["function"]["name"] for s in self.specs()} else None
        if fn is None:
            return json.dumps({"error": f"no tool named {name}"}), "unknown tool"
        try:
            return json.dumps(fn(**(args or {})), default=str), None
        except ToolError as exc:
            return json.dumps({"error": str(exc)}), str(exc)
        except TypeError as exc:
            return json.dumps({"error": f"bad arguments: {exc}"}), "bad arguments"

    def specs(self) -> list[dict]:
        def tool(name, text, props, required=()):
            return {"type": "function", "function": {"name": name, "description": text,
                    "parameters": {"type": "object", "properties": props, "required": list(required)}}}
        lst = lambda d, values: {"type": "array", "items": {"type": "string", "enum": values}, "description": d}
        age = {"age_min": {"type": "integer", "description": "lowest age in years, included"},
               "age_max": {"type": "integer", "description": "age in years the range stops before"}}
        filters = {"makes": lst("car makes; empty list for all", self.makes), "fuel_types": lst("fuel types; empty list for all", self.fuels), **age}
        return [
            tool("set_dashboard", "Change the dashboard filters. Pass only what should change; reset=true restores the defaults first.",
                 {**filters, "reset": {"type": "boolean"}}),
            tool("listing_stats", "Number of used-car listings, median asking price and median mileage for a filter. Omitted filters mean all.", filters),
            tool("watch_list", "Car models scored on faults and value kept, and which are on the watch list.",
                 {"make": {"type": "string", "description": "optional make to narrow the list"}}),
            tool("findings", "The written results of one part of the project.",
                 {"topic": {"type": "string", "enum": list(TOPICS),
                            "description": "residual_value: price model and value range. service_risk: faults and watch list. insurance: claims and fleet loss. "
                                           "powertrain: electric versus combustion. listing_text_extraction: language model reading car adverts (stage 1A). "
                                           "complaint_text_extraction: language model reading complaints (stage 1B). document_questions: question answering over documents (stage 2)."}},
                 ["topic"]),
            tool("ask_documents", "Search recalls, owner complaints and reports and return a checked answer with sources. Slow; use for specific recalls or complaints.",
                 {"question": {"type": "string"}}, ["question"]),
        ]
