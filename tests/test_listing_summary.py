"""The published listing summary: no small groups exposed, exact counts, close medians, and the hosted dashboard."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.deliverables import summary as S
from src.deliverables.data import filter_listings

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cars():
    rng = np.random.default_rng(0)
    n = 6000
    frame = pd.DataFrame({
        "make": rng.choice(["alpha", "beta", "gamma"], n, p=[0.5, 0.45, 0.05]),
        "fuel_type": rng.choice(["petrol", "diesel", None], n, p=[0.6, 0.39, 0.01]),
        "age_years": rng.uniform(0, 12, n),
    })
    frame["price"] = (30000 * np.exp(-0.12 * frame["age_years"]) * rng.lognormal(0, 0.3, n)).round()
    frame["mileage_km"] = (15000 * frame["age_years"] * rng.lognormal(0, 0.4, n)).round()
    return frame


def test_small_groups_publish_only_their_count(cars):
    groups = S.summarise(cars)
    small = groups["n"] < S.MIN_GROUP
    assert small.any() and (~small).any()
    value_cols = [c for c in groups.columns if c.startswith(("price_", "mileage_km_"))]
    assert groups.loc[small, value_cols].isna().all().all()
    assert groups.loc[~small, value_cols].notna().all().all()
    assert groups["n"].sum() == len(cars)
    assert set(groups.columns) == set(S.KEYS) | {"n"} | set(value_cols)  # nothing per listing


def test_counts_are_exact_and_medians_close(cars):
    groups = S.summarise(cars)
    for makes, fuels, ages in [((), (), (0, 10)), (("alpha",), ("diesel",), (2, 7)), (("beta", "alpha"), (), (5, 12))]:
        view = filter_listings(cars, makes, fuels, ages)
        part = S.filter_groups(groups, makes, fuels, ages)
        assert int(part["n"].sum()) == len(view)
        for col in S.VALUES:
            assert S.median(part, col) == pytest.approx(view[col].median(), rel=0.03)


def test_no_median_when_most_listings_are_in_small_groups(cars):
    groups = S.summarise(cars)
    rare = S.filter_groups(groups, (), ("unknown",), (0, 12))  # 1% of listings, spread thin
    assert S.coverage(rare) < S.MIN_COVERAGE
    assert np.isnan(S.median(rare, "price"))
    chart = S.by_age_and_fuel(S.filter_groups(groups, ("alpha",), (), (0, 12)))
    assert set(chart.columns) == {"age", "fuel_type", "median", "size"} and chart["median"].notna().any()


@pytest.mark.skipif(not (ROOT / "reports/DE/dashboard" / S.FILE).exists(), reason="no published summary")
def test_hosted_dashboard_runs_from_the_summary(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("FLEETRISK_SUMMARY_ONLY", "1")
    app = AppTest.from_file(str(ROOT / "dashboard/app.py"), default_timeout=60).run()
    assert not app.exception
    assert any("Hosted version" in i.value for i in app.info)
    listings = next(m for m in app.metric if m.label == "Listings")
    total = pd.read_csv(ROOT / "reports/DE/dashboard" / S.FILE).query("age < 10")["n"].sum()
    assert listings.value == f"{total:,}"
    assert not app.chat_input  # the assistant needs the local model and the listings
