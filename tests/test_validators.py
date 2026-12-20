import numpy as np
import pandas as pd

from src.pipeline import validators as v


def test_required_columns():
    df = pd.DataFrame({"a": [1]})
    assert v.check_required_columns(df, ["a"]).passed
    r = v.check_required_columns(df, ["a", "b"])
    assert not r.passed and "b" in r.detail


def test_missing_share():
    df = pd.DataFrame({"a": [1, None, 3, 4]})
    assert not v.check_missing(df, ["a"], 0.1)[0].passed
    assert v.check_missing(df, ["a"], 0.3)[0].passed


def test_range():
    df = pd.DataFrame({"x": [1, 5, 99]})
    r = v.check_range(df, "x", 0, 10)
    assert not r.passed and r.n_affected == 1


def test_duplicates_and_unique_key():
    df = pd.DataFrame({"k": [1, 1, 2], "v": [5, 5, 6]})
    assert v.check_duplicates(df, ["k", "v"], 0.5).n_affected == 1
    assert not v.check_duplicates(df, ["k", "v"], 0.1).passed
    assert not v.check_unique_key(df, "k").passed


def test_row_count():
    assert v.check_row_count(100, None, 0.1).passed
    assert v.check_row_count(105, 100, 0.1).passed
    assert not v.check_row_count(150, 100, 0.1).passed


def test_psi_same_vs_shifted():
    rng = np.random.default_rng(0)
    a = pd.Series(rng.normal(0, 1, 5000)); b = pd.Series(rng.normal(0, 1, 5000))
    assert v.population_stability_index(b, a) < 0.05
    assert v.population_stability_index(pd.Series(rng.normal(2, 1, 5000)), a) > 0.25


def test_distribution_shift_without_reference_passes():
    assert v.check_distribution_shift(pd.Series([1, 2, 3]), None, "x", 0.25).passed


def test_unmapped_labels():
    s = pd.Series(["Petrol", "Diesel", "Steam"])
    r = v.check_unmapped_labels(s, {"petrol": "petrol", "diesel": "diesel"}, "fuel")
    assert not r.passed and "steam" in r.detail


def test_relation_counts_orphans_without_failing():
    child = pd.DataFrame({"id": [1, 2, 9]}); parent = pd.DataFrame({"id": [1, 2, 3]})
    r = v.check_relation(child, parent, "id", "orphans")
    assert r.passed and r.n_affected == 1
