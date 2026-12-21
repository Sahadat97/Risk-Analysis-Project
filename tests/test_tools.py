from types import SimpleNamespace

import pandas as pd
import pytest

from src.tools import TOOLS, ToolContext, ToolError, parse, run, specs, to_json


@pytest.fixture
def ctx(tmp_path):
    cars = pd.DataFrame({"make": ["bmw", "bmw", "audi"], "fuel_type": ["diesel", "petrol", "electric"],
                         "age_years": [1.5, 4.0, 2.2], "price": [30000, 20000, 40000], "mileage_km": [20000, 60000, 15000]})
    watch = pd.DataFrame({"model_key": ["BMW 3 SERIES"], "powertrain": ["combustion"], "defect_score": [0.7],
                          "retention_36m": [0.54], "watch": [True]})
    o = SimpleNamespace(cfg=SimpleNamespace(currency="EUR"), tables={"service_risk/watch_list": watch}, dir=tmp_path,
                        findings={m: ("intro", []) for m in ("residual_value", "service_risk", "insurance", "powertrain")})
    return ToolContext(o, cars)


def test_inputs_are_lenient_about_shape():
    a = parse("listing_stats", {"makes": "BMW, audi", "age_min": "1", "age_max": 3.0})
    assert a.makes == ["BMW", "audi"] and (a.age_min, a.age_max) == (1, 3)
    assert parse("set_dashboard", {"makes": None}).makes == []


def test_errors_name_missing_and_invalid_fields():
    with pytest.raises(ToolError) as e:
        parse("findings", {"bad": 1})
    assert e.value.missing_fields == ["topic"] and e.value.invalid_fields == ["bad"]
    with pytest.raises(ToolError) as e:
        parse("listing_stats", {"age_min": "old", "age_max": "older"})
    assert str(e.value) == "ages must be whole numbers of years" and e.value.invalid_fields == ["age_min", "age_max"]
    with pytest.raises(ToolError, match="no tool named"):
        parse("drop_table", {})


def test_data_checks_name_the_field(ctx):
    with pytest.raises(ToolError) as e:
        run(ctx, "listing_stats", {"makes": ["bwm"]})
    assert "Close: bmw" in str(e.value) and e.value.invalid_fields == ["makes"]
    with pytest.raises(ToolError) as e:
        run(ctx, "set_dashboard", {"age_min": 4, "age_max": 2})
    assert e.value.invalid_fields == ["age_min", "age_max"]


def test_set_dashboard_returns_filters_and_changes_nothing(ctx):
    current = {"makes": ["bmw"], "fuel_types": [], "age_min": 0, "age_max": 5}
    out = run(ctx, "set_dashboard", {"fuel_types": ["diesel"]}, current=current)
    assert out.filters.model_dump() == {"makes": ["bmw"], "fuel_types": ["diesel"], "age_min": 0, "age_max": 5}
    assert current["fuel_types"] == [] and out.listings_shown == 1
    assert run(ctx, "set_dashboard", {"reset": True}, current=current).filters.model_dump() == ctx.default


def test_outputs_are_typed_and_specs_cover_every_tool(ctx):
    out = run(ctx, "listing_stats", {"makes": ["bmw"]})
    assert isinstance(out, TOOLS["listing_stats"].out) and out.median_asking_price == 25000
    assert '"note"' in to_json(out) and "median_asking_price" not in to_json(run(ctx, "listing_stats", {"fuel_types": [], "age_min": 3, "age_max": 4}))
    assert run(ctx, "watch_list", {"make": "bmw"}).models[0].watch is True
    assert [s["function"]["name"] for s in specs(ctx)] == list(TOOLS)
    with pytest.raises(ToolError, match="not available"):
        run(ctx, "ask_documents", {"question": "recall?"})


def test_arguments_that_are_not_an_object():
    with pytest.raises(ToolError) as e:
        parse("listing_stats", ["bmw"])
    assert e.value.invalid_fields == ["arguments"]
