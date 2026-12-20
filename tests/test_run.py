import pandas as pd
import yaml

from src.pipeline.run import run
from src.pipeline.loader import ColumnsMissing, load_dataset
from src.pipeline.config import load_config

CFG = {
    "country": "XX", "currency": "EUR", "output_dir": "reports/XX",
    "fuel_labels": {"petrol": "petrol", "diesel": "diesel"},
    "datasets": {
        "cars": {"path": "data/raw/cars.csv",
                 "columns": {"price": "p", "mileage_km": "km", "fuel_type": "fuel"},
                 "checks": {"required": ["price", "mileage_km"], "max_missing_share": 0.0,
                            "ranges": {"price": [100, 100000]}, "row_count_tolerance": 0.2,
                            "shift_columns": ["price"], "max_psi": 0.25}},
        "other": {"path": "data/raw/other.csv", "columns": {"a": "a"}, "checks": {"required": ["a"]}},
    },
}


def setup(tmp_path, prices):
    (tmp_path / "config").mkdir(exist_ok=True); (tmp_path / "data/raw").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config/XX.yaml").write_text(yaml.safe_dump(CFG))
    pd.DataFrame({"p": prices, "km": [1000] * len(prices), "fuel": ["Petrol"] * len(prices)}).to_csv(tmp_path / "data/raw/cars.csv", index=False)


def test_clean_run_writes_report_and_state(tmp_path):
    setup(tmp_path, list(range(1000, 2000)))
    assert run("XX", root=tmp_path) == 0           # 'other' is missing but not strict
    assert (tmp_path / "reports/XX/data_checks.md").exists()
    assert (tmp_path / "reports/XX/last_run.json").exists()
    assert "NOT RUN" in (tmp_path / "reports/XX/data_checks.md").read_text()


def test_strict_fails_when_dataset_missing(tmp_path):
    setup(tmp_path, list(range(1000, 2000)))
    assert run("XX", root=tmp_path, strict=True) == 1


def test_bad_range_fails(tmp_path):
    setup(tmp_path, [50] + list(range(1000, 1100)))
    assert run("XX", root=tmp_path) == 1


def test_second_run_detects_shift_and_row_change(tmp_path):
    setup(tmp_path, list(range(1000, 2000)))
    assert run("XX", root=tmp_path) == 0
    setup(tmp_path, list(range(50000, 50400)))     # 60% fewer rows and a very different price level
    assert run("XX", root=tmp_path) == 1


def test_wrong_column_mapping_is_reported_not_crashed(tmp_path):
    setup(tmp_path, [1000, 2000])
    pd.DataFrame({"zzz": [1]}).to_csv(tmp_path / "data/raw/cars.csv", index=False)
    cfg = load_config("XX", root=tmp_path)
    try:
        load_dataset(cfg.datasets["cars"])
        assert False
    except ColumnsMissing as exc:
        assert "Columns in file" in str(exc)
    assert run("XX", root=tmp_path) == 0
