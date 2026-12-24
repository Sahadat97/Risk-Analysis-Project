"""Document questions with one retry, as a LangGraph graph around the stage 2 search and checks:

    answer -> END                       it passed the checks, or the model said the documents do not hold the answer
    answer -> reword -> retry -> END    a check withheld it

The retry searches again with a reworded question, lets the model choose from the new finds and the documents already read,
and asks for a shorter answer. The same checks decide whether that answer is given. The retry never loosens a check.

Not used by default: on 36 new questions it added 3 right answers and 3 wrong ones (reports/DE/rag/findings.md).

    python -m src.lang.rag_graph --country DE --ask "your question"
    python -m src.lang.rag_graph --country DE --eval test3"""
from __future__ import annotations

import argparse
import json
from typing import TypedDict

import yaml
from langgraph.graph import END, START, StateGraph

from src.modules.rag.evaluate import answer_scores
from src.modules.rag.pipeline import Rag
from src.modules.rag.run import load_rag
from src.pipeline.config import load_config

from .tracing import Trace, add_flag

QUERY_SCHEMA = {"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}}}
RETRY_AFTER = ("quote", "number", "verify", "invalid reply")  # not "declined": then the model found no answer to repair


class RagState(TypedDict, total=False):
    question: str
    query: str | None    # the reworded question
    docs: list[int]      # rows of the documents given to the model last
    first: dict          # the first answer, as `Rag.checked_answer` returns it
    result: dict


class RetryRag:
    """Has the same `ask` as `Rag`, plus `first` and `query` in its result, so it can stand in for it."""

    def __init__(self, rag: Rag, trace: Trace | None = None):
        self.rag, self.trace, llm = rag, trace or Trace(), rag.s["llm"]
        self.trace.watch_model(rag.llm)
        llm["answer_prompt_retry"] = llm["answer_prompt_v2"] + llm["retry_prompt"]
        g = StateGraph(RagState)
        g.add_node("answer", self._answer)
        g.add_node("reword", self._reword)
        g.add_node("retry", self._retry)
        g.add_edge(START, "answer")
        g.add_conditional_edges("answer", lambda s: "reword" if s["result"]["stopped_by"] in RETRY_AFTER else END, ["reword", END])
        g.add_edge("reword", "retry")
        g.add_edge("retry", END)
        self.graph = g.compile(name="document_questions")

    def _find(self, query: str) -> list[int]:
        return self.rag.candidates(query, self.rag.embedder.query(query))

    def _answer(self, s: RagState) -> dict:
        docs = self.rag.rerank(s["question"], self._find(s["question"]))
        result = self.rag.checked_answer(s["question"], docs)
        return {"docs": docs, "first": result, "result": result}

    def _reword(self, s: RagState) -> dict:
        data = self.rag.llm.ask("reword", self.rag.s["llm"]["reword_prompt"], f"Question: {s['question']}", QUERY_SCHEMA)["data"]
        return {"query": (data["query"].strip() if data else "") or s["question"]}

    def _retry(self, s: RagState) -> dict:
        pool = list(dict.fromkeys(s["docs"] + self._find(s["query"])))
        docs = self.rag.rerank(s["question"], pool)  # judged against the question that was asked, not the reworded one
        return {"docs": docs, "result": self.rag.checked_answer(s["question"], docs, prompt="answer_prompt_retry")}

    def ask(self, q: str) -> dict:
        with self.trace.scope(engine="graph"):
            end = self.graph.invoke({"question": q, "query": None})
        return end["result"] | {"documents": [self.rag.ids[i] for i in end["docs"]], "first": end["first"], "query": end["query"]}


def evaluate(cfg, rag: Rag, name: str, trace: Trace | None = None) -> None:
    """Scores each question's first answer (what stage 2 gives today) and its answer after the retry, from the same run."""
    qs = yaml.safe_load((cfg.root / rag.s["question_sets"][name]).read_text(encoding="utf-8"))
    system, rows = RetryRag(rag, trace), []
    for i, q in enumerate(qs, 1):
        rows.append({**q, "run": system.ask(q["question"])})
        r = rows[-1]["run"]
        print(f"{i}/{len(qs)} {q['id']} first: {r['first']['stopped_by'] or 'answered'}" +
              (f" -> retry: {r['stopped_by'] or 'answered'}" if r["query"] else ""), flush=True)
    before, after = ({r["id"]: r["run"]["first"] for r in rows}, {r["id"]: r["run"] for r in rows})
    ans = {"no retry": answer_scores(qs, before), "one retry": answer_scores(qs, after)}
    retried = sum(r["run"]["query"] is not None for r in rows)
    out = cfg.output_dir / "rag"
    (out / f"eval_{name}_retry.json").write_text(json.dumps({"model": rag.s["llm"]["model"], "questions": len(qs), "retried": retried, "answers": ans}, indent=2), encoding="utf-8")
    # full answers quote complaint text, so they stay in data/clean
    (cfg.root / "data" / "clean" / cfg.country / f"rag_answers_{name}_retry.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    facts = [("Answered, of the answerable questions", "answered", "answerable"), ("Expected fact present (reports and recalls)", "fact_correct", "fact_questions"),
             ("Cited a right document", "cited_relevant", "answerable"), ("Declined when the documents hold no answer", "declined", "unanswerable")]
    lines = [f"# Document questions with one retry ({name} questions)", "",
             f"{len(qs)} questions written by an AI assistant, not checked by a person. A check withheld the first answer to {retried}, and those were retried once.", "",
             "| Measure | No retry (v2) | One retry |", "| --- | --- | --- |",
             *[f"| {label} | " + " | ".join(f"{a[x]} of {a[n]}" for a in ans.values()) + " |" for label, x, n in facts], "",
             "These checks do not tell whether an answer is true. That needs reading; see `findings.md`.", ""]
    (out / f"results_{name}_retry.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--country", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--ask")
    g.add_argument("--eval", metavar="SET")
    add_flag(p)
    a = p.parse_args()
    try:
        trace = Trace(a.trace)
    except KeyError as exc:
        p.error(exc.args[0])
    cfg = load_config(a.country)
    rag, _ = load_rag(cfg)
    try:
        if a.eval:
            evaluate(cfg, rag, a.eval, trace)
            return
        r = RetryRag(rag, trace).ask(a.ask)
    finally:
        trace.close()
    print(r["answer"] + ("\nSources: " + ", ".join(r["citations"]) if r["answerable"] else "\n(not answerable from the documents)"))
    if r["query"]:
        print("Searched again for:", r["query"])


if __name__ == "__main__":
    main()
