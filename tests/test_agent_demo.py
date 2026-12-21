"""Recorded agent runs for the hosted dashboard: every run kept, verdicts required, filters replayed as suggestions."""
import json
from pathlib import Path

import pytest

from src.deliverables import agent_demo as D

ROOT = Path(__file__).resolve().parents[1]
START = {"makes": [], "fuel_types": [], "age_min": 0, "age_max": 10}


def run(question, answer, steps, filters=START):
    return {"question": question, "answer": answer, "steps": steps, "seconds": 3.21, "model": "m", "filters": filters}


def tool(name, error=None):
    return {"kind": "tool", "tool": name, "args": {"x": 1}, "error": error, "seconds": 0.1}


ANSWERS = [
    {"id": "a", "run": run("Show BMW.", "Done.", [tool("set_dashboard")], {**START, "makes": ["bmw"]})},
    {"id": "b", "run": run("Show Lucid.", "No Lucid.", [tool("set_dashboard", "not a make")])},
    {"id": "c", "run": run("Lease rate?", "Cannot answer.", [{"kind": "reminder"}, tool("findings")])},
]


def test_every_run_is_kept_with_its_verdict():
    demo = D.build(ANSWERS, {"a": ["right", ""], "b": ["right", "kept filters"], "c": ["wrong", "x"]}, START, {"model": "m"})
    assert [r["id"] for r in demo["runs"]] == ["a", "b", "c"]
    assert demo["counts"] == {"right": 2, "wrong": 1}
    a, b, c = demo["runs"]
    assert a["suggested_filters"]["makes"] == ["bmw"] and b["suggested_filters"] is None and c["suggested_filters"] is None
    assert c["reminded"] and not a["reminded"] and b["tools"][0]["error"] == "not a make"


@pytest.mark.parametrize("verdicts", [{"a": ["right", ""], "b": ["right", ""]},
                                      {"a": ["right", ""], "b": ["right", ""], "c": ["fine", ""]}])
def test_verdicts_must_cover_every_run(verdicts):
    with pytest.raises(ValueError):
        D.build(ANSWERS, verdicts, START, {})


@pytest.mark.skipif(not (ROOT / "reports/DE/dashboard" / D.FILE).exists(), reason="no recorded runs")
def test_hosted_panel_replays_runs_and_applies_their_filters(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("FLEETRISK_SUMMARY_ONLY", "1")
    demo = json.loads((ROOT / "reports/DE/dashboard" / D.FILE).read_text(encoding="utf-8"))
    app = AppTest.from_file(str(ROOT / "dashboard/app.py"), default_timeout=60).run()
    assert not app.exception and len(app.selectbox(key="demo_pick").options) == len(demo["runs"])
    i = next(i for i, r in enumerate(demo["runs"]) if r["suggested_filters"] and r["suggested_filters"]["makes"])
    app.selectbox(key="demo_pick").set_value(i).run()
    assert any(demo["runs"][i]["answer"][:40] in m.value for m in app.markdown)
    app.button(key="demo_apply").click().run()
    assert app.multiselect(key="f_makes").value == demo["runs"][i]["suggested_filters"]["makes"]
