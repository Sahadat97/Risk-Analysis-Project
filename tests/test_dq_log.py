import pandas as pd

from src.pipeline.dq_log import DataQualityLog


def test_filter_logs_removed_rows():
    df = pd.DataFrame({"price": [0, 100, 200, None]})
    log = DataQualityLog()
    out = log.filter(df, df["price"] > 0, "cars", "drop zero or missing prices")
    assert len(out) == 2
    e = log.entries[0]
    assert (e.rows_before, e.rows_removed) == (4, 2)


def test_save_writes_csv_and_json(tmp_path):
    log = DataQualityLog()
    log.record("d", "rule", 10, 1, "note")
    log.save(tmp_path)
    assert (tmp_path / "dq_log.csv").exists() and (tmp_path / "dq_log.json").exists()
    assert pd.read_csv(tmp_path / "dq_log.csv").loc[0, "rows_removed"] == 1


def test_empty_log_has_columns():
    assert list(DataQualityLog().to_frame().columns) == ["dataset", "rule", "rows_before", "rows_removed", "note"]
