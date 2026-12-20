import io
import zipfile

import numpy as np
import pandas as pd

from src.modules.service_risk import analysis as an
from src.modules.service_risk.components import component_groups
from src.modules.service_risk.fetch import CMPL_ZIP, RCL_ZIP, download
from src.modules.service_risk.load import read_raw, standardise
from src.pipeline.dq_log import DataQualityLog


def test_component_groups_handle_commas_and_multiple_groups():
    assert component_groups("SERVICE BRAKES, HYDRAULIC:ANTILOCK") == ["brakes"]
    assert set(component_groups("ENGINE,POWER TRAIN")) == {"engine", "power_train"}
    assert component_groups("HYBRID PROPULSION SYSTEM: INVERTER") == ["hybrid_ev_propulsion"]
    assert component_groups("FUEL/PROPULSION SYSTEM") == ["fuel_system"]
    assert component_groups(None) == ["other"] and component_groups("UNKNOWN OR OTHER") == ["other"]


def test_download_keeps_bytes_and_skips_existing(tmp_path):
    calls = []

    def opener(req, timeout):
        calls.append(req.full_url)
        return io.BytesIO(b"zipbytes")

    assert download(tmp_path, opener) == [CMPL_ZIP, RCL_ZIP] and (tmp_path / CMPL_ZIP).read_bytes() == b"zipbytes"
    assert download(tmp_path, opener) == [] and len(calls) == 2


def _zip(path, rows):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("x.txt", "".join("\t".join(r) + "\r\n" for r in rows))


def _cmpl(odi, make, model, year, component, prod="V"):
    f = [""] * 51
    f[1], f[3], f[4], f[5], f[6], f[7], f[8], f[11], f[16], f[45] = odi, make, model, year, "N", "20160325", "N", component, "20160401", prod
    return f


def test_read_raw_matches_name_variants_and_combines_components(tmp_path):
    models = [{"make": "MERCEDES-BENZ", "model": "C-CLASS", "nhtsa_pattern": r"^(C-CLASS|C ?300)$"}]
    _zip(tmp_path / CMPL_ZIP, [_cmpl("1", "MERCEDES-BENZ", "C300", "2015", "ENGINE"), _cmpl("1", "MERCEDES-BENZ", "C300", "2015", "POWER TRAIN"),
                               _cmpl("2", "MERCEDES BENZ", "C 300", "2015", "AIR BAGS"), _cmpl("3", "MERCEDES-BENZ", "CLA250", "2015", "ENGINE"),
                               _cmpl("4", "MERCEDES-BENZ", "C300", "1999", "ENGINE"), _cmpl("5", "MERCEDES-BENZ", "C300", "2015", "TIRES", prod="T")])
    rec = [""] * 29
    rec[1], rec[2], rec[3], rec[4], rec[10], rec[15] = "15V1", "MERCEDES-BENZ", "C 300", "2015", "V", "20160624"
    _zip(tmp_path / RCL_ZIP, [rec])
    c, r = read_raw(tmp_path, models, [2015])
    assert list(c["odi_number"]) == ["1", "2"] and c["components"].iloc[0] == "ENGINE|POWER TRAIN"
    assert list(r["campaign"]) == ["15V1"]


def test_standardise_parses_dates_and_logs_rules():
    comp = pd.DataFrame({"model_key": ["A"] * 5, "make": "A", "model": "A", "model_year": 2015,
                         "odi_number": [1, 1, 2, 3, 4], "crash": False, "fire": False, "injuries": 0, "deaths": 0,
                         "date_incident": ["20160325", "20160325", "20120325", "20171231", "bad"],
                         "date_filed": ["20160401", "20160401", "20160401", "20170105", "20160401"],
                         "components": "ENGINE"})
    rec = pd.DataFrame({"model_key": ["A"], "make": "A", "model": "A", "model_year": 2015, "campaign": ["20V1"],
                        "report_date": ["20160624"], "component": "X"})
    log = DataQualityLog()
    c, cc, r = standardise(comp, rec, log)
    assert list(c["odi_number"]) == [1]                       # repeated, early-dated, future-incident and unreadable rows dropped
    assert abs(c["age_years"].iloc[0] - 1.23) < 0.05          # 25 March 2016 is 1.23 years after 1 Jan 2015
    assert r["report_date"].iloc[0].month == 6
    assert {e.rule for e in log.entries if e.rows_removed} >= {"drop repeated complaint for the same model year"}


def test_rates_count_only_years_sold_and_each_year_a_campaign_covers():
    c, cc = _complaints({"A B": [1.0] * 20})
    c.loc[10:, "model_year"] = 2016
    r = pd.DataFrame({"model_key": "A B", "model_year": [2015, 2016], "campaign": "15V1", "age_years": 1.0})
    models = [{"make": "A", "model": "B", "family": "x", "powertrain": "combustion"}]
    s = an.model_summary(c, cc, r, models, [2015, 2016, 2017], 5, min_per_year=5).iloc[0]
    assert s["model_years_sold"] == 2 and s["recall_campaigns_per_model_year"] == 1.0 and s["complaints_per_model_year"] == 10


def _complaints(ages_by_model):
    rows = []
    for key, ages in ages_by_model.items():
        rows += [{"model_key": key, "model_year": 2015, "age_years": a, "crash": False, "fire": False} for a in ages]
    c = pd.DataFrame(rows)
    cc = pd.DataFrame({"complaint_idx": c.index, "component_group": "engine"})
    return c, cc


def test_timing_curve_is_monotone_and_reaches_one():
    c, cc = _complaints({"A": list(np.linspace(0, 4.9, 300))})
    models = [{"make": "A", "model": "", "powertrain": "combustion"}]
    models[0]["model"] = ""
    c["model_key"] = "A "
    curves, med = an.timing_curves(c, cc, models, [2015], 5)
    g = curves[(curves["kind"] == "powertrain")].sort_values("age_years")["cumulative_share"]
    assert g.is_monotonic_increasing and g.iloc[-1] > 0.99 and g.iloc[0] >= 0


def test_watch_list_flags_only_models_high_on_both():
    summary = pd.DataFrame({"model_key": list("ABCD"), "family": "x", "powertrain": "combustion",
                            "n_complaints_early": [500, 500, 500, 50],
                            "recall_campaigns_per_model_year": [5, 1, 5, 9], "costly_component_share": [0.6, 0.2, 0.6, 0.9],
                            "early_share_under_2y": [0.5, 0.1, 0.5, 0.9], "complaints_per_model_year": 100})
    retention = pd.DataFrame({"model_key": list("ABCD"), "retention_36m": [0.5, 0.5, 0.8, 0.4], "n_young": 99, "n_mid": 99})
    w = an.watch_list(summary, retention).set_index("model_key")
    assert w.loc["A", "watch"] and not w.loc["B", "watch"] and not w.loc["C", "watch"]
    assert pd.isna(w.loc["D", "defect_score"]) and w.loc["D", "note"] == "too few complaints to score"
    assert an.watch_stability(summary, retention) == {"A": 3}


def test_retention_needs_enough_listings():
    rows = [{"make": "bmw", "model": "BMW 320", "age_months": 6, "price": 40000}] * 40
    rows += [{"make": "bmw", "model": "BMW 320", "age_months": 40, "price": 28000}] * 40
    models = [{"make": "BMW", "model": "3 SERIES", "listing": {"make": "bmw", "pattern": "^BMW 3\\d\\d"}},
              {"make": "TESLA", "model": "MODEL S", "listing": None}]
    r = an.retention_from_listings(pd.DataFrame(rows), models, 30).set_index("model_key")
    assert abs(r.loc["BMW 3 SERIES", "retention_36m"] - 0.7) < 1e-9 and np.isnan(r.loc["TESLA MODEL S", "retention_36m"])
