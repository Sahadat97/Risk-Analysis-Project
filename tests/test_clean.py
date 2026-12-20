import pandas as pd

from src.pipeline.clean import clean_dataset
from src.pipeline.config import DatasetConfig
from src.pipeline.dq_log import DataQualityLog

FUEL = {"petrol": "petrol", "diesel": "diesel", "diesel hybrid": "hybrid"}


def ds(cleaning):
    return DatasetConfig(name="cars", path="x", columns={}, cleaning=cleaning)


def test_shifted_rows_are_dropped_and_logged():
    df = pd.DataFrame({"fuel_type": ["Petrol", "07/2004", "Manual", "Diesel Hybrid"], "price": ["1000", "KLIMA", "x", "2000"]})
    log = DataQualityLog()
    out = clean_dataset(df, ds({"valid_fuel_labels": True, "numeric": ["price"], "standardise_fuel": True}), FUEL, log)
    assert list(out["fuel_type"]) == ["petrol", "hybrid"]
    assert list(out["price"]) == [1000, 2000]
    assert log.entries[0].rows_removed == 2


def test_drop_outside_keeps_missing_and_cap_keeps_rows():
    df = pd.DataFrame({"km": [100.0, 600000.0, None], "exposure": [0.5, 1.7, 1.0]})
    log = DataQualityLog()
    out = clean_dataset(df, ds({"drop_outside": {"km": [0, 500000]}, "cap": {"exposure": 1.0}}), FUEL, log)
    assert len(out) == 2 and out["exposure"].max() == 1.0
    assert [e.rows_removed for e in log.entries] == [1, 0]


def test_no_rules_returns_frame_unchanged():
    df = pd.DataFrame({"a": [1]})
    assert clean_dataset(df, ds({}), FUEL, DataQualityLog()) is df
