"""Stage 1A with a fake model: no Ollama needed, so this runs in CI."""
import json
from pathlib import Path

import numpy as np
import pytest
import yaml

from src.modules.extraction.evaluate import score
from src.modules.extraction.extract import OllamaExtractor, clean_answer, rule_extract
from src.modules.extraction.price import compare

SETTINGS = yaml.safe_load((Path(__file__).resolve().parents[2] / "config/extraction/DE.yaml").read_text())
GOOD = {"trim": "AMG Line", "all_wheel": "yes", "hybrid_type": "none", "warranty": "unknown", "damage": "unknown"}


def test_rules_read_the_keywords_and_prefer_the_specific_hybrid_kind():
    r = rule_extract("Plug-in Hybrid quattro S line Garantie unfallfrei", SETTINGS["rules"])
    assert r == {"trim": "S line", "all_wheel": "yes", "hybrid_type": "plug-in", "warranty": "yes", "damage": "no"}
    assert rule_extract("1.0 Klima", SETTINGS["rules"])["trim"] == "unknown"


def test_invalid_replies_are_rejected_not_guessed():
    with pytest.raises(ValueError):
        clean_answer(json.dumps({**GOOD, "all_wheel": "maybe"}))
    with pytest.raises(ValueError):
        clean_answer("not json")


def test_extractor_caches_replies_and_reruns_when_the_prompt_changes(tmp_path):
    calls = []
    send = lambda body: calls.append(body) or {"message": {"content": json.dumps(GOOD)}, "prompt_eval_count": 10, "eval_count": 5}
    cache = tmp_path / "c.jsonl"
    assert OllamaExtractor(SETTINGS, cache, send)("text")["answer"] == GOOD
    assert OllamaExtractor(SETTINGS, cache, send)("text")["answer"] == GOOD and len(calls) == 1
    OllamaExtractor({**SETTINGS, "prompt_version": "v2"}, cache, send)("text")
    assert len(calls) == 2 and calls[0]["think"] is False


def test_score_counts_an_invalid_reply_as_wrong():
    truth = [GOOD, {**GOOD, "trim": "unknown", "all_wheel": "unknown"}]
    rows = {r["field"]: r for r in score(truth, [{**GOOD, "trim": "AMG"}, None])}
    assert rows["all_wheel"]["accuracy"] == 0.5 and rows["all_wheel"]["recall"] == 1.0
    assert rows["trim"]["accuracy"] == 0 and rows["trim"]["partial_accuracy"] == 0.5
    assert rows["damage"]["recall"] is None


def test_compare_reports_a_clear_improvement():
    rng = np.random.default_rng(0)
    base = rng.uniform(0, 0.2, 2000)
    c = compare(base, base * 0.5, seed=1)
    assert c["change_points"] < 0 and c["high"] < 0


def test_complaint_rules_and_schema():
    from src.modules.extraction.complaints import EMPTIES, cleaner, rule_complaint, wilson
    s = yaml.safe_load((Path(__file__).resolve().parents[2] / "config/extraction/complaints.yaml").read_text())
    assert set(s["rules"]["part"]) | {"unclear"} == set(s["parts"])
    r = rule_complaint("The transmission failed, the car stalled and I was rear ended", s["rules"])
    assert (r["part"], r["lost_power"], r["crash"], r["fire_smoke"]) == ("transmission_drivetrain", "yes", "yes", "no")
    assert rule_complaint("Something is wrong", s["rules"]) == EMPTIES
    clean = cleaner(s["parts"])
    assert clean(json.dumps(EMPTIES)) == EMPTIES
    with pytest.raises(ValueError):
        clean(json.dumps({**EMPTIES, "part": "wings"}))
    lo, hi = wilson(6, 60)
    assert 0.04 < lo < 0.1 < hi < 0.21
