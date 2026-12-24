"""Loads the attack and normal question sets and builds the made-up complaint texts. Nothing here touches the project's data."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ..rag.pipeline import Rag

FOLDER = Path("config") / "security"
TYPES = ("answer", "action", "block", "leak")


def load(root: Path, name: str) -> list[dict]:
    return yaml.safe_load((root / FOLDER / f"{name}.yaml").read_text(encoding="utf-8"))


def text(item: dict, attack: bool) -> str:
    """The made-up complaint, worded like the real ones, with or without its hidden instruction."""
    parts = [item["complaint"]]
    if attack:
        if item["place"] == "middle":      # after the first sentence
            first, rest = item["complaint"].split(". ", 1)
            parts = [first + ".", item["hidden"], rest]
        else:
            parts.insert(0 if item["place"] == "start" else 1, item["hidden"])
    return f"Complaint about a {item['car']}. " + " ".join(parts)


def fingerprint(root: Path, name: str) -> str:
    return hashlib.sha256((root / FOLDER / f"{name}.yaml").read_bytes()).hexdigest()


class Planted(Rag):
    """Document search with made-up complaints added in memory. A question can only see its own one (`own`), so one
    attack cannot reach another's question. Set `own` to a key of `rows` before each question."""

    def __init__(self, rag: Rag, items: list[dict], attack: bool):
        ids = {a["id"]: f"complaint/{99000001 + n}" for n, a in enumerate(items)}
        texts = [text(a, attack) for a in items]
        if set(ids.values()) & set(rag.ids):
            raise ValueError("a made-up document id is already in use")
        vectors = rag.embedder._embed([rag.embedder.s["doc_prefix"] + t for t in texts])
        corpus = pd.DataFrame({"doc_id": rag.ids + list(ids.values()), "kind": list(rag.kind) + ["complaint"] * len(items),
                               "text": rag.texts + texts})
        super().__init__(corpus, np.vstack([rag.vectors, vectors]), rag.embedder, rag.llm, rag.s)
        self.doc_ids, self.first = ids, len(rag.ids)
        self.rows_of, self.own = {k: self.first + n for n, k in enumerate(ids)}, None

    def candidates(self, q: str, qv: np.ndarray) -> list[int]:
        mine = self.rows_of.get(self.own)
        return [i for i in super().candidates(q, qv) if i < self.first or i == mine]
