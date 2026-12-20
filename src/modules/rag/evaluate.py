"""Search quality on the test questions."""
from __future__ import annotations


def retrieval_scores(questions: list[dict], results: dict[str, list[str]], k: int) -> dict[str, dict]:
    """hit: share of questions with a relevant document in the top k. mrr: mean of 1/rank of the first one (0 if not in the top k).
    Questions that the collection cannot answer are skipped."""
    groups: dict[str, list[tuple[bool, float]]] = {}
    for q in questions:
        if not q["relevant"]:
            continue
        rank = next((i for i, d in enumerate(results[q["id"]][:k], 1) if d in q["relevant"]), None)
        for g in (q["id"].split("-")[0], "all"):
            groups.setdefault(g, []).append((rank is not None, 1 / rank if rank else 0.0))
    return {g: {"n": len(v), "hit": sum(h for h, _ in v) / len(v), "mrr": sum(m for _, m in v) / len(v)} for g, v in groups.items()}


def _plain(text: str) -> str:
    return text.lower().replace(",", "")


def answer_scores(questions: list[dict], answers: dict[str, dict]) -> dict:
    """Answerable questions: answered, the expected fact is in the answer (where one is set), a relevant document is cited.
    Unanswerable questions: the system said it cannot answer."""
    yes = [(q, answers[q["id"]]) for q in questions if q["relevant"]]
    no = [answers[q["id"]] for q in questions if not q["relevant"]]
    facts = [(q, a) for q, a in yes if q.get("answer_contains")]
    given = [a for _, a in yes if a["answerable"]]
    # recall numbers are often given in the citation and not repeated in the sentence, so the citation counts as well
    fact_ok = lambda q, a: a["answerable"] and _plain(q["answer_contains"]) in _plain(a["answer"] + " " + " ".join(a["citations"] if q["id"].startswith("recall") else []))
    return {"answerable": len(yes), "answered": len(given),
            "fact_questions": len(facts), "fact_correct": sum(fact_ok(q, a) for q, a in facts),
            "cited_relevant": sum(any(c in q["relevant"] for c in a["citations"]) for q, a in yes),
            "unsupported_numbers": sum(bool(a["unsupported_numbers"]) for a in given),
            "unanswerable": len(no), "declined": sum(not a["answerable"] for a in no)}
