import shutil

import numpy as np
import pandas as pd
import pytest

from src.modules.insurance.data import prepare, split_by_policy
from src.modules.insurance.models import FrequencyGlm, SeverityGlm, calibration
from src.modules.insurance.run import compare_with_r
from src.modules.insurance.simulate import simulate_years, summarise
from src.pipeline.dq_log import DataQualityLog

PARAMS = {"claim_count_cap": 4}


def synthetic(n=20000, seed=0):
    rng = np.random.default_rng(seed)
    freq = pd.DataFrame({"policy_id": np.arange(n), "exposure": rng.uniform(0.2, 1.0, n), "driver_age": rng.integers(18, 90, n),
                         "vehicle_age": rng.integers(0, 25, n), "vehicle_power": rng.integers(4, 12, n),
                         "bonus_malus": rng.integers(50, 120, n), "area": rng.choice(list("ABCDEF"), n), "density": rng.integers(10, 5000, n)})
    rate = 0.1 * np.where(freq["driver_age"] < 26, 2.0, 1.0)
    freq["claim_count"] = rng.poisson(rate * freq["exposure"])
    ids = np.repeat(freq["policy_id"].to_numpy(), freq["claim_count"])
    sev = pd.DataFrame({"policy_id": ids, "claim_amount": rng.gamma(2.0, 1000.0, len(ids))})
    return freq, sev


def test_join_drops_orphans_flags_mismatch_and_caps_counts():
    freq, sev = synthetic(500)
    freq.loc[0, "claim_count"] = 9
    sev = pd.concat([sev, pd.DataFrame({"policy_id": [10**9], "claim_amount": [5.0]})], ignore_index=True)
    log = DataQualityLog()
    policies, claims = prepare(freq, sev, PARAMS, log)
    assert log.entries[0].rows_removed == 1 and 10**9 not in set(claims["policy_id"])
    assert policies.loc[0, "count_mismatch"] and policies.loc[0, "claim_count"] == 4


def test_models_are_calibrated_and_split_keeps_policies_apart():
    policies, claims = prepare(*synthetic(100000), PARAMS, DataQualityLog())
    tr, te, ctr, cte = split_by_policy(policies, claims, 0.2, 1)
    assert set(tr.policy_id).isdisjoint(te.policy_id) and set(ctr.policy_id).isdisjoint(cte.policy_id)
    n = FrequencyGlm().fit(tr).predict_rate(te) * te["exposure"].to_numpy()
    assert abs(n.sum() / te["claim_count"].sum() - 1) < 0.1
    capped = SeverityGlm(cap=3000).fit(ctr)
    assert capped.load > 0 and abs(capped.predict(cte).mean() / cte["claim_amount"].mean() - 1) < 0.15
    table = calibration(n / te["exposure"].to_numpy(), te["claim_count"].to_numpy(), te["exposure"].to_numpy())
    assert len(table) == 10 and table["actual"].sum() == te["claim_count"].sum()


def test_simulation_percentiles_cap_and_swing():
    rates, amounts = np.full(1000, 0.1), np.array([100.0] * 99 + [100000.0])
    base = summarise(simulate_years(rates, amounts, 4000, 1))
    assert base["p99"] >= base["p95"] >= base["expected_loss"]
    assert abs(base["expected_loss"] / (100 * amounts.mean()) - 1) < 0.1
    assert summarise(simulate_years(rates, amounts, 4000, 1, cap=1000))["p99"] < base["p99"]
    swing = simulate_years(rates, amounts, 4000, 1, sigma_year=0.3)["claims"]
    assert swing.var() > simulate_years(rates, amounts, 4000, 1)["claims"].var()


@pytest.mark.skipif(not shutil.which("Rscript"), reason="R not installed")
def test_r_glm_matches_python(tmp_path):
    policies, _ = prepare(*synthetic(), PARAMS, DataQualityLog())
    res = compare_with_r(policies, FrequencyGlm().fit(policies), tmp_path, tmp_path)
    assert res["status"] == "ok" and res["terms_compared"] == res["terms_python"] == res["terms_r"]
    assert res["max_abs_difference"] < 1e-5


def test_calibration_ranks_by_annual_risk_with_equal_exposure():
    exposure = np.array([0.1, 1.0] * 500)
    annual = np.linspace(0.05, 0.5, 1000)
    t = calibration(annual, annual * exposure, exposure)
    assert np.allclose(t["actual_to_predicted"], 1) and t["predicted_per_year"].is_monotonic_increasing
    assert t["exposure"].max() / t["exposure"].min() < 1.1
