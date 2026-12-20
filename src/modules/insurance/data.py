"""Module 3, step 1: join policies and claims, log every rule, build the rating factors."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.pipeline.dq_log import DataQualityLog

DRIVER_BINS = ([18, 21, 26, 31, 41, 51, 71, 200], ["d1_18-20", "d2_21-25", "d3_26-30", "d4_31-40", "d5_41-50", "d6_51-70", "d7_71+"])
VEHICLE_BINS = ([0, 1, 5, 10, 15, 200], ["v1_0", "v2_1-4", "v3_5-9", "v4_10-14", "v5_15+"])


def add_factors(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["driver_band"] = pd.cut(out["driver_age"], DRIVER_BINS[0], right=False, labels=DRIVER_BINS[1]).astype(str)
    out["vehicle_band"] = pd.cut(out["vehicle_age"], VEHICLE_BINS[0], right=False, labels=VEHICLE_BINS[1]).astype(str)
    out["power_band"] = "p" + out["vehicle_power"].clip(upper=9).astype(int).astype(str)
    out["log_bm"] = np.log(out["bonus_malus"].clip(upper=150))
    out["log_density"] = np.log(out["density"])
    out["area"] = out["area"].astype(str)
    return out


def prepare(freq: pd.DataFrame, sev: pd.DataFrame, params: dict, log: DataQualityLog) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (policies, claims). Claims without a policy are dropped; count mismatches are flagged, not removed."""
    policies = freq.copy()
    sev = log.filter(sev, sev["policy_id"].isin(policies["policy_id"]), "claims", "drop claims without a policy")
    sev = log.filter(sev, sev["claim_amount"] > 0, "claims", "drop claims with no positive amount")

    recorded = policies["policy_id"].map(sev.groupby("policy_id").size()).fillna(0).astype(int)
    policies["claims_with_amount"] = recorded
    policies["count_mismatch"] = recorded != policies["claim_count"]
    log.record("policies", "flag claim count that disagrees with the claims file", len(policies), 0,
               f"{int(policies['count_mismatch'].sum())} policies flagged (kept)")

    cap = params["claim_count_cap"]
    n_capped = int((policies["claim_count"] > cap).sum())
    policies["claim_count"] = policies["claim_count"].clip(upper=cap)
    policies["claims_with_amount"] = policies["claims_with_amount"].clip(upper=cap)
    log.record("policies", f"cap claim count at {cap}", len(policies), 0, f"{n_capped} policies capped (kept)")

    policies = add_factors(policies)
    claims = sev.merge(policies.drop(columns=["claim_count", "claims_with_amount", "count_mismatch"]), on="policy_id", how="left")
    return policies.reset_index(drop=True), claims.reset_index(drop=True)


def split_by_policy(policies: pd.DataFrame, claims: pd.DataFrame, share: float, seed: int):
    """Random hold-out by policy, so a policy's claims never appear on both sides."""
    test_mask = np.random.default_rng(seed).random(len(policies)) < share
    test_ids = set(policies.loc[test_mask, "policy_id"])
    in_test = claims["policy_id"].isin(test_ids)
    return policies[~test_mask], policies[test_mask], claims[~in_test], claims[in_test]
