from pathlib import Path

import pytest
import yaml

from src.pipeline.config import ConfigError, PROJECT_ROOT, load_config


def write_cfg(tmp_path: Path, data: dict, name="XX") -> Path:
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / f"{name}.yaml").write_text(yaml.safe_dump(data))
    return tmp_path


def good():
    return {"country": "XX", "currency": "EUR",
            "datasets": {"a": {"path": "data/raw/a.csv", "columns": {"price": "p"}, "checks": {"required": ["price"]}}}}


def test_shipped_de_config_loads():
    cfg = load_config("DE", root=PROJECT_ROOT)
    assert cfg.country == "DE" and cfg.currency == "EUR"
    assert {"used_cars", "fremtpl2_freq", "fremtpl2_sev"} <= set(cfg.datasets)


def test_loads_minimal_config(tmp_path):
    cfg = load_config("XX", root=write_cfg(tmp_path, good()))
    assert cfg.datasets["a"].path == tmp_path / "data/raw/a.csv"


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="No config file"):
        load_config("ZZ", root=tmp_path)


def test_missing_key(tmp_path):
    bad = good(); del bad["currency"]
    with pytest.raises(ConfigError, match="currency"):
        load_config("XX", root=write_cfg(tmp_path, bad))


def test_required_column_without_mapping(tmp_path):
    bad = good(); bad["datasets"]["a"]["checks"]["required"] = ["mileage"]
    with pytest.raises(ConfigError, match="no column mapping"):
        load_config("XX", root=write_cfg(tmp_path, bad))


def test_country_must_match_filename(tmp_path):
    with pytest.raises(ConfigError, match="file is for"):
        load_config("YY", root=write_cfg(tmp_path, good(), name="YY"))


def test_relation_unknown_dataset(tmp_path):
    bad = good(); bad["relations"] = [{"name": "r", "child": "a", "parent": "nope", "key": "k"}]
    with pytest.raises(ConfigError, match="unknown dataset"):
        load_config("XX", root=write_cfg(tmp_path, bad))
