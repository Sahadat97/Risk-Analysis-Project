"""Module 5: a second market needs a config file and data, no code change. Runs end to end on a small SYNTHETIC sample.

This proves the mechanism only. The numbers it produces are meaningless."""
import re
from pathlib import Path

import pandas as pd
import yaml

from src.run import run
from tests.modules.test_residual_value import synthetic

ROOT = Path(__file__).resolve().parents[1]
CFG = {
    "country": "XX", "currency": "CHF", "market_name": "Testland", "output_dir": "reports/XX",
    "fuel_labels": {"benzin": "petrol", "diesel": "diesel", "petrol": "petrol"},
    "datasets": {"used_cars": {
        "path": "data/raw/listings.csv",
        "columns": {"price": "preis", "mileage_km": "km", "registration_date": "erstzulassung", "make": "marke", "model": "modell",
                    "fuel_type": "treibstoff", "power_kw": "kw", "transmission_type": "getriebe"},
        "cleaning": {"standardise_fuel": True},
        "checks": {"required": ["price", "mileage_km"], "max_missing_share": 0.0, "ranges": {"price": [100, 1000000]},
                   "shift_columns": ["price"], "row_count_tolerance": 0.2,
                   "dates": {"registration_date": {"format": "%m/%Y", "min": "2000-01-01", "max": "2023-12-31"}}}}},
    "modules": {"residual_value": {
        "dataset": "used_cars", "snapshot_date": "2023-06-30", "horizon_months": 36, "min_price": 500, "outlier_robust_z": 6.0,
        "min_model_listings": 50, "holdout_share": 0.2, "seed": 1, "lease_start_max_age_months": 12,
        "simulation": {"n_vehicles": 100, "n_years": 200, "sigma_market": 0.05, "sigma_fuel": 0.05, "rv_uplift": 0.0}}},
}


def setup(root: Path, cars: pd.DataFrame):
    (root / "config").mkdir(exist_ok=True)
    (root / "data/raw").mkdir(parents=True, exist_ok=True)
    (root / "config/XX.yaml").write_text(yaml.safe_dump(CFG))
    names = {raw: std for std, raw in CFG["datasets"]["used_cars"]["columns"].items()}
    cars.rename(columns={v: k for k, v in names.items()}).to_csv(root / "data/raw/listings.csv", index=False)


def sample():
    cars = synthetic(8000)
    cars.loc[cars["fuel_type"] == "petrol", "fuel_type"] = "Benzin"
    return cars


def test_new_country_runs_from_config_only(tmp_path):
    setup(tmp_path, sample())
    assert run("XX", root=tmp_path) == 0
    summary = (tmp_path / "reports/XX/summary.md").read_text()
    assert "| Module 1: residual value | done |" in summary and "Testland listings" in summary
    assert "German" not in summary
    assert (tmp_path / "data/clean/XX/used_cars.parquet").exists()


def test_failed_check_stops_the_models(tmp_path):
    cars = sample()
    cars.loc[0, "registration_date"] = "01/2050"
    setup(tmp_path, cars)
    assert run("XX", root=tmp_path) == 1
    assert "no model was run" in (tmp_path / "reports/XX/summary.md").read_text()
    assert not (tmp_path / "reports/XX/residual_value").exists()


def test_vehicle_age_shift_is_detected_on_the_next_run(tmp_path):
    cars = sample()
    setup(tmp_path, cars)
    assert run("XX", root=tmp_path) == 0
    older = cars.assign(registration_date=cars["registration_date"].str[:3] + "2001")
    setup(tmp_path, older)
    assert run("XX", root=tmp_path) == 1
    assert "shift[registration_date] | FAIL" in (tmp_path / "reports/XX/data_checks.md").read_text()


def test_code_holds_no_target_country_names():
    words = re.compile(r"\b(German|Germany|French|France|Italian|Italy|Spain|Spanish|Dutch|Netherlands|Austria|Belgium)\b")
    hits = [f"{p.relative_to(ROOT)}: {m.group(0)}" for p in (ROOT / "src").rglob("*.py") for m in words.finditer(p.read_text())]
    assert not hits, hits
