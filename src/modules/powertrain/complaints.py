"""Module 4, step 3: split the Module 2 complaints by powertrain, with battery, charging and drivetrain as own themes."""
from __future__ import annotations

import pandas as pd

THEMES: dict[str, tuple[str, ...]] = {
    "traction battery": ("TRACTION BATTERY",),
    "charging": ("CHARGING",),
    "hybrid or electric drive": ("HYBRID PROPULSION", "PROPULSION SYSTEM:INVERTER", "ELECTRIC PROPULSION"),
    "12V/low-voltage battery": ("12V/24V/48V BATTERY",),
    "drivetrain (power train)": ("POWER TRAIN",),
    "engine": ("ENGINE",),
    "electrical system (any)": ("ELECTRICAL SYSTEM",),
    "brakes": ("BRAKES",),
    "suspension and steering": ("SUSPENSION", "STEERING"),
}


def theme_shares(complaints: pd.DataFrame, models: list[dict]) -> pd.DataFrame:
    """Share of each powertrain's complaints that mention each theme (a complaint can mention several)."""
    pt = {f"{m['make']} {m['model']}": m["powertrain"] for m in models}
    c = complaints.assign(powertrain=complaints["model_key"].map(pt)).dropna(subset=["powertrain"])
    totals = c.groupby("powertrain").size()
    rows = []
    for theme, keywords in THEMES.items():
        hit = c["components"].fillna("").str.upper().map(lambda s: any(k in s for k in keywords))
        counts = c[hit].groupby("powertrain").size()
        for p, n in totals.items():
            rows.append({"theme": theme, "powertrain": p, "complaints": int(counts.get(p, 0)), "share": float(counts.get(p, 0) / n),
                         "all_complaints": int(n), "models": int(c[c["powertrain"] == p]["model_key"].nunique())})
    return pd.DataFrame(rows)
