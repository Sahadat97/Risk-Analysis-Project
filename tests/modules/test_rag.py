from pathlib import Path

import yaml

from src.modules.rag.corpus import split_markdown
from src.modules.rag.evaluate import retrieval_scores
from src.modules.rag.search import Bm25, rrf


def test_split_markdown_keeps_title_and_heading_and_respects_the_limit():
    chunks = split_markdown("# T\nintro\n## A\n" + "\n".join(["x" * 40] * 10) + "\n## B\nend", "f", 150)
    assert chunks[0]["text"] == "T\nintro" and chunks[-1]["text"] == "T - B\nend"
    assert sum(c["heading"] == "A" for c in chunks) > 1 and all(c["text"].startswith("T") for c in chunks)
    assert sum(c["text"].count("x" * 40) for c in chunks) == 10


def test_bm25_prefers_the_rare_matching_word():
    s = Bm25(["the brakes failed on the car", "the car radio restarts", "the car paint flakes"])
    assert s.search("radio car", 3)[0] == 1
    assert s.search("zebra", 3) == []


def test_rrf_rewards_agreement_between_rankings():
    assert rrf([[1, 2, 3], [4, 2, 5]], 60)[0] == 2


def test_retrieval_scores_skip_unanswerable_questions():
    qs = [{"id": "report-1", "relevant": ["a"]}, {"id": "report-2", "relevant": ["z"]}, {"id": "none-1", "relevant": []}]
    r = retrieval_scores(qs, {"report-1": ["b", "a"], "report-2": ["b"], "none-1": ["b"]}, 5)
    assert r["all"] == {"n": 2, "hit": 0.5, "mrr": 0.25}


def test_question_file_is_complete():
    qs = yaml.safe_load((Path(__file__).resolve().parents[2] / "config/rag/questions.yaml").read_text())
    assert len(qs) == 50 and len({q["id"] for q in qs}) == 50 and sum(not q["relevant"] for q in qs) == 10


class FakeModel:
    def __init__(self, replies):
        self.replies = replies

    def ask(self, task, system, user, schema):
        return {"data": self.replies[task], "error": None}


def _rag(replies):
    import numpy as np
    import pandas as pd
    from src.modules.rag.pipeline import Rag
    corpus = pd.DataFrame({"doc_id": ["r#1", "rc/1", "c/1", "c/2"], "kind": ["report", "recall", "complaint", "complaint"],
                           "text": ["Median error is 8.9%", "Recall of steering nut", "radio restarts", "brakes failed"]})
    s = {"search": {"candidates": 10, "per_kind": {"report": 1, "recall": 1, "complaint": 2}, "rrf_k": 60, "top_k": 2},
         "llm": {"rerank_prompt": "", "answer_prompt": "", "answer_prompt_v2": "", "verify_prompt": "", "rerank_chars": 100}}

    class E:
        def query(self, q):
            return np.eye(4, dtype="float32")[0]
    return Rag(corpus, np.eye(4, dtype="float32"), E(), FakeModel(replies), s)


def test_every_document_kind_reaches_the_reranker():
    rag = _rag({})
    assert set(rag.candidates("brakes", rag.embedder.query(""))) == {0, 1, 2, 3}


def test_answer_needs_a_valid_citation_and_flags_unsupported_numbers():
    ask = lambda best, **a: _rag({"answer": {"answerable": True, **a}}).answer("error?", [i - 1 for i in best if i < 5])
    good = ask([1, 99], answer="It is 8.9%.", citations=[1])
    assert good["answerable"] and good["citations"] == ["r#1"] and good["unsupported_numbers"] == []
    assert ask([1], answer="It is 7.5%.", citations=[1])["unsupported_numbers"] == ["7.5"]
    assert not ask([1], answer="It is 8.9%.", citations=[9])["answerable"]


def test_rerank_falls_back_to_search_order():
    rag = _rag({"rerank": None})
    assert rag.rerank("q", [3, 2, 1]) == [3, 2]


def test_answer_scores():
    from src.modules.rag.evaluate import answer_scores
    qs = [{"id": "report-1", "relevant": ["a"], "answer_contains": "4075401"}, {"id": "none-1", "relevant": []}]
    a = {"answerable": True, "answer": "EUR 4,075,401", "citations": ["a"], "unsupported_numbers": []}
    r = answer_scores(qs, {"report-1": a, "none-1": {**a, "answerable": False}})
    assert (r["fact_correct"], r["cited_relevant"], r["declined"]) == (1, 1, 1)


def test_embeddings_are_saved_and_reused(tmp_path):
    from src.modules.rag.embed import Embedder
    calls = []
    send = lambda body: calls.append(1) or {"embeddings": [[3.0, 4.0]] * len(body["input"])}
    e = Embedder({"model": "m", "doc_prefix": "", "query_prefix": "", "batch": 2, "ollama_url": ""}, send)
    v = e.documents(["a", "b", "c"], tmp_path, log=lambda *a, **k: None)
    assert v.shape == (3, 2) and abs(v[0, 0] - 0.6) < 1e-6 and len(calls) == 2
    e.documents(["a", "b", "c"], tmp_path)
    assert len(calls) == 2


def test_quote_check():
    from src.modules.rag.pipeline import quote_found
    text = "Expected annual loss is EUR 0.80m if the fleet behaves like full-year policies."
    assert quote_found("expected annual loss is EUR 0.80m", text) and quote_found("0.80m", text)
    assert not quote_found("the largest claim was EUR 0.80m in total", text) and not quote_found("", text)


def test_checked_answer_stops_bad_answers():
    def run(answer="It is 8.9%.", quote="Median error is 8.9%", answerable=True, supported=True, right_subject=True):
        return _rag({"rerank": {"best": [1]}, "answer v2": {"evidence": [{"document": 1, "quote": quote}], "answer": answer, "answerable": answerable},
                     "verify": {"reason": "", "supported": supported, "right_subject": right_subject}}).ask("error?")
    assert run()["answerable"] and run()["citations"] == ["r#1"]
    assert run(quote="made up words here")["stopped_by"] == "quote"
    assert run(answer="It is 7.5%.")["stopped_by"] == "number"
    assert run(supported=False)["stopped_by"] == "verify" and run(right_subject=False)["stopped_by"] == "verify"
    r = run(answerable=False)
    assert r["stopped_by"] == "declined" and not r["answerable"]
