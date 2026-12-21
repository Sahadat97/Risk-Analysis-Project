"""Typed inputs and outputs of the tools. Shape checks live here; checks that need the data (is this a make in the
listings?) live in `core.py`.

Inputs are lenient where a language model is sloppy: a list can come as "bmw, audi", an age as "3" or 3.0."""
from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict


def as_list(value) -> list[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, str):
        value = [v.strip() for v in value.split(",")]
    if not isinstance(value, (list, tuple)):
        raise ValueError("must be a list of names")
    return [str(v).strip() for v in value if str(v).strip()]


def whole_years(value):
    if value is None:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("ages must be whole numbers of years")


Names = Annotated[list[str] | None, BeforeValidator(as_list)]
Years = Annotated[int | None, BeforeValidator(whole_years)]


# ---- inputs ---------------------------------------------------------------------------------------------------------
class FilterArgs(BaseModel):
    """A filter on the listings. A field that is not given keeps its base value; ages run from age_min up to,
    not including, age_max. Unknown fields are ignored, as before the tools were typed."""
    model_config = ConfigDict(extra="ignore")
    makes: Names = None
    fuel_types: Names = None
    age_min: Years = None
    age_max: Years = None


class SetDashboardArgs(FilterArgs):
    reset: bool | None = None


class ListingStatsArgs(FilterArgs):
    pass


class WatchListArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)
    make: str | None = None


class FindingsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str


class AskDocumentsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)
    question: str


# ---- outputs --------------------------------------------------------------------------------------------------------
class Filters(BaseModel):
    makes: list[str]
    fuel_types: list[str]
    age_min: int
    age_max: int


class DashboardOut(BaseModel):
    filters: Filters
    listings_shown: int


class ListingStatsOut(BaseModel):
    filters: Filters
    listings: int
    currency: str
    median_asking_price: int | None = None
    median_mileage_km: int | None = None
    note: str | None = None


class WatchRow(BaseModel):
    model_key: str
    powertrain: str
    defect_score: float | None
    retention_36m: float | None
    watch: bool


class WatchListOut(BaseModel):
    models: list[WatchRow]
    meaning: str


class FindingsOut(BaseModel):
    topic: str
    text: str


class AskDocumentsOut(BaseModel):
    answer: str
    sources: list[str]
    answered: bool
    note: str
