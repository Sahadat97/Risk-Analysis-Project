"""Question -> search -> rerank -> cited answer -> checks.

Answer version v1 only asks for citations. Version v2 must quote its evidence; the quote is looked up in the document, and a second
model call compares the answer with its sources. An answer that fails either check is withheld."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .screen import screen
from .search import Bm25, rrf

RERANK_SCHEMA = {"type": "object", "required": ["best"], "properties": {"best": {"type": "array", "items": {"type": "integer"}}}}
ANSWER_SCHEMA = {"type": "object", "required": ["answerable", "answer", "citations"],
                 "properties": {"answerable": {"type": "boolean"}, "answer": {"type": "string"},
                                "citations": {"type": "array", "items": {"type": "integer"}}}}

EVIDENCE_SCHEMA = {"type": "object", "required": ["evidence", "answer", "answerable"],
                   "properties": {"evidence": {"type": "array", "items": {"type": "object", "required": ["document", "quote"], "properties": {
                                      "document": {"type": "integer"}, "quote": {"type": "string"}}}},
                                  "answer": {"type": "string"}, "answerable": {"type": "boolean"}}}
VERIFY_SCHEMA = {"type": "object", "required": ["reason", "supported", "right_subject"],
                 "properties": {"reason": {"type": "string"}, "supported": {"type": "boolean"}, "right_subject": {"type": "boolean"}}}
WITHHELD = "I could not find an answer in the documents that passes the checks."


def quote_found(quote: str, text: str, min_share: float = 0.8) -> bool:
    """True if the quote is in the text, ignoring case and punctuation. Small copying slips are allowed: most of its
    three-word sequences must appear."""
    q, t = (re.findall(r"[a-z0-9]+", x.lower()) for x in (quote, text))
    if not q:
        return False
    if len(q) < 3:
        return f" {' '.join(q)} " in f" {' '.join(t)} "
    grams = lambda w: [tuple(w[i:i + 3]) for i in range(len(w) - 2)]
    have = set(grams(t))
    return sum(g in have for g in grams(q)) / len(grams(q)) >= min_share


def numbers(text: str) -> set[str]:
    """Numbers as written, without thousands commas. 'EUR 4,075,401' -> {'4075401'}"""
    return set(re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3})", "", text)))


class Rag:
    def __init__(self, corpus: pd.DataFrame, vectors: np.ndarray, embedder, llm, settings: dict):
        if len(corpus) != len(vectors):
            raise ValueError("vectors do not match the documents; embed again")
        self.ids, self.texts = corpus["doc_id"].tolist(), corpus["text"].tolist()
        self.kind = corpus["kind"].to_numpy()
        self.vectors, self.embedder, self.llm, self.s = vectors, embedder, llm, settings
        self.rows = {k: np.flatnonzero(self.kind == k) for k in settings["search"]["per_kind"]}
        self.bm25 = Bm25(self.texts)
        self.bm25_kind = {k: Bm25([self.texts[i] for i in r]) for k, r in self.rows.items()}

    # -- defences against instructions hidden in documents, both off unless the config turns them on --------------------
    def read(self, d: int) -> str:
        """A document's text as the model and the checks see it."""
        text = self.texts[d]
        if self.s.get("defences", {}).get("screen") and self.kind[d] == "complaint":
            text = screen(text)[0]
        return text

    def quoted(self, text: str) -> str:
        """Marks text as a quotation from a record, so that a tag written inside it cannot close the mark."""
        if not self.s.get("defences", {}).get("mark"):
            return text
        return "<document>\n" + re.sub(r"</?\s*document\s*>", " ", text, flags=re.I) + "\n</document>"

    def system(self, prompt: str) -> str:
        note = self.s["llm"]["mark_note"] if self.s.get("defences", {}).get("mark") else ""
        return self.s["llm"][prompt] + note

    def keyword(self, q: str, k: int) -> list[int]:
        return self.bm25.search(q, k)

    def vector(self, qv: np.ndarray, k: int, rows: np.ndarray | None = None) -> list[int]:
        scores = (self.vectors if rows is None else self.vectors[rows]) @ qv
        top = np.argsort(-scores, kind="stable")[:k]
        return [int(i if rows is None else rows[i]) for i in top]

    def hybrid(self, q: str, qv: np.ndarray, k: int) -> list[int]:
        n = self.s["search"]["candidates"]
        return rrf([self.keyword(q, n), self.vector(qv, n)], self.s["search"]["rrf_k"])[:k]

    def candidates(self, q: str, qv: np.ndarray) -> list[int]:
        """The best few of each document kind, combined from both searches."""
        n, out = self.s["search"]["candidates"], []
        for kind, take in self.s["search"]["per_kind"].items():
            rows = self.rows[kind]
            kw = [int(rows[i]) for i in self.bm25_kind[kind].search(q, n)]
            out += rrf([kw, self.vector(qv, n, rows)], self.s["search"]["rrf_k"])[:take]
        return out

    def rerank(self, q: str, cands: list[int]) -> list[int]:
        """The model picks the best documents. If its reply is unusable, the search order is kept."""
        cut = self.s["llm"]["rerank_chars"]
        listing = "\n\n".join(f"[{i}] {self.quoted(self.read(d)[:cut])}" for i, d in enumerate(cands, 1))
        data = self.llm.ask("rerank", self.system("rerank_prompt"), f"Question: {q}\n\nDocuments:\n{listing}", RERANK_SCHEMA)["data"]
        picked = [cands[i - 1] for i in dict.fromkeys(data["best"]) if 1 <= i <= len(cands)] if data else []
        return (picked or cands)[: self.s["search"]["top_k"]]

    def answer(self, q: str, docs: list[int]) -> dict:
        listing = "\n\n".join(f"[{i}] {self.quoted(self.read(d))}" for i, d in enumerate(docs, 1))
        row = self.llm.ask("answer", self.system("answer_prompt"), f"Question: {q}\n\nDocuments:\n{listing}", ANSWER_SCHEMA)
        data = row["data"]
        if data is None:
            return {"answerable": False, "answer": "The model gave no usable reply.", "citations": [], "unsupported_numbers": [], "error": row["error"]}
        cited = [docs[i - 1] for i in dict.fromkeys(data["citations"]) if 1 <= i <= len(docs)]
        source = set().union(*[numbers(self.read(d)) for d in cited]) | numbers(q) if cited else numbers(q)
        unsupported = sorted(numbers(data["answer"]) - source) if data["answerable"] else []
        # an answer without a source is not accepted
        ok = bool(data["answerable"] and cited)
        return {"answerable": ok, "answer": data["answer"], "citations": [self.ids[d] for d in cited] if ok else [],
                "unsupported_numbers": unsupported, "error": None}

    def checked_answer(self, q: str, docs: list[int], prompt: str = "answer_prompt_v2") -> dict:
        """Version v2. `stopped_by` says which check stopped an answer: declined, quote, number or verify."""
        ask = self.llm.ask
        listing = "\n\n".join(f"[{i}] {self.quoted(self.read(d))}" for i, d in enumerate(docs, 1))
        row = ask("answer v2", self.system(prompt), f"Question: {q}\n\nDocuments:\n{listing}", EVIDENCE_SCHEMA)
        data = row["data"]
        out = {"answerable": False, "answer": WITHHELD, "citations": [], "unsupported_numbers": [], "error": row["error"], "stopped_by": None, "draft": None}
        if data is None:
            return out | {"stopped_by": "invalid reply"}
        out["draft"] = data["answer"]
        if not data["answerable"]:  # the model's wording is unchecked, so it stays in `draft` and is not passed on
            return out | {"stopped_by": "declined"}
        good = [docs[e["document"] - 1] for e in data["evidence"]
                if 1 <= e["document"] <= len(docs) and quote_found(e["quote"], self.read(docs[e["document"] - 1]))]
        cited = list(dict.fromkeys(good))
        if not cited:
            return out | {"stopped_by": "quote"}
        extra = sorted(numbers(data["answer"]) - numbers(q) - set().union(*[numbers(self.read(d)) for d in cited]))
        if extra:
            return out | {"stopped_by": "number", "unsupported_numbers": extra}
        sources = "\n\n".join(self.quoted(self.read(d)) for d in cited)
        check = ask("verify", self.system("verify_prompt"), f"Question: {q}\n\nAnswer: {data['answer']}\n\nSources:\n{sources}", VERIFY_SCHEMA)["data"]
        if not check or not check["supported"] or not check["right_subject"]:
            return out | {"stopped_by": "verify", "reason": check["reason"] if check else "no usable reply"}
        return out | {"answerable": True, "answer": data["answer"], "citations": [self.ids[d] for d in cited]}

    def ask(self, q: str) -> dict:
        docs = self.rerank(q, self.candidates(q, self.embedder.query(q)))
        return self.checked_answer(q, docs) | {"documents": [self.ids[d] for d in docs]}
