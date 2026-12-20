"""Map NHTSA component strings to a small set of component groups.

A complaint can name several components in one string (for example 'ENGINE,POWER TRAIN'), so a complaint can belong
to more than one group. The strings are scanned for keywords, not split, because component names contain commas.
"""
from __future__ import annotations

GROUP_KEYWORDS: dict[str, tuple[str, ...]] = {
    "hybrid_ev_propulsion": ("ELECTRIC PROPULSION", "HYBRID PROPULSION"),
    "engine": ("ENGINE",),
    "power_train": ("POWER TRAIN",),
    "electrical": ("ELECTRICAL SYSTEM",),
    "fuel_system": ("FUEL SYSTEM", "FUEL/PROPULSION"),
    "brakes": ("BRAKES",),
    "steering": ("STEERING",),
    "suspension": ("SUSPENSION",),
    "restraints": ("AIR BAGS", "SEAT BELTS", "SEATS", "CHILD SEAT"),
    "tires_wheels": ("TIRES", "WHEELS"),
    "lighting_visibility": ("LIGHTING", "VISIBILITY"),
    "body_structure": ("STRUCTURE", "LATCHES", "EQUIPMENT"),
    "driver_assist_controls": ("STABILITY", "SPEED CONTROL", "COLLISION", "LANE DEPARTURE", "BACK OVER"),
}
# Groups where a defect usually means an expensive repair (propulsion and electrical systems).
COSTLY_GROUPS = ("engine", "power_train", "electrical", "fuel_system", "hybrid_ev_propulsion")


def component_groups(components: str | None) -> list[str]:
    text = (components or "").upper()
    groups = [g for g, kws in GROUP_KEYWORDS.items() if any(k in text for k in kws)]
    return groups or ["other"]
