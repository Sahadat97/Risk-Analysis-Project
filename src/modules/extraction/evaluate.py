"""Agreement between an extractor and the labelled rows."""
from __future__ import annotations

import re

EMPTY = {"trim": "unknown", "all_wheel": "unknown", "hybrid_type": "none", "warranty": "unknown", "damage": "unknown"}


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def score(truth: list[dict], pred: list[dict | None], empties: dict = EMPTY) -> list[dict]:
    """One row per field. A missing (invalid) prediction counts as wrong, never as 'unknown'.

    precision: of the values the extractor found, the share that match the label.
    recall: of the values in the labels, the share the extractor got right."""
    out = []
    for field, empty in empties.items():
        same = (lambda a, b: norm(a) == norm(b))
        right = sum(p is not None and same(t[field], p[field]) for t, p in zip(truth, pred))
        labelled = [i for i, t in enumerate(truth) if norm(t[field]) != norm(empty)]
        found = [i for i, p in enumerate(pred) if p is not None and norm(p[field]) != norm(empty)]
        hit = sum(pred[i] is not None and same(truth[i][field], pred[i][field]) for i in labelled)
        row = {"field": field, "n": len(truth), "accuracy": right / len(truth), "n_labelled": len(labelled), "n_found": len(found),
               "precision": hit / len(found) if found else None, "recall": hit / len(labelled) if labelled else None,
               "always_empty_accuracy": 1 - len(labelled) / len(truth), "partial_accuracy": None}
        if field == "trim":       # one value containing the other: 'AMG Line' vs 'AMG Line Plus'
            def close(a, b):
                x, y = norm(a), norm(b)
                return x == y or ("unknown" not in (x, y) and (x in y or y in x))
            row["partial_accuracy"] = sum(p is not None and close(t[field], p[field]) for t, p in zip(truth, pred)) / len(truth)
        out.append(row)
    return out
