"""Checks on the deliverable helpers that need no real data."""
import re

from src.deliverables.data import parse_results
from src.deliverables.powerbi import MEASURES, RELATIONSHIPS


def test_parse_results_splits_title_finding_and_caveat():
    text = "# Module\n\nA note.\n\n## Findings\n\n1. **First thing.** It is 5%. *Caveat:* small sample.\n2. **Value kept** from a to b. *Caveat:* none.\n\n## Other\n3. **No.** x\n"
    intro, items = parse_results(text)
    assert intro == "A note."
    assert items == [("First thing", "It is 5%.", "small sample."), ("Value kept", "from a to b.", "none.")]


def test_dax_measures_and_relationships_use_known_tables():
    used = {m for text in list(MEASURES.values()) + [c for pair in RELATIONSHIPS for c in pair] for m in re.findall(r"\b((?:dim|fact)_\w+)", text)}
    assert used <= {"dim_fuel", "dim_make", "dim_service_model", "fact_listings", "fact_value_range", "fact_complaints", "fact_insurance", "fact_powertrain"}
