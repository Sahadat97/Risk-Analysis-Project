"""Stage 2.  python -m src.modules.rag.run --country DE --eval test     scores on a question set
             python -m src.modules.rag.run --country DE --ask "..."     one cited answer

Needs Module 2's database and an Ollama server with the two models named in config/rag/<CC>.yaml.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter

import yaml

from src.modules.service_risk.fetch import bulk_dir
from src.pipeline.config import load_config

from .corpus import build_corpus
from .embed import Embedder
from .evaluate import answer_scores, retrieval_scores
from .llm import JsonModel
from .pipeline import Rag
from .store import make_store


def load_rag(cfg) -> tuple[Rag, dict]:
    s = yaml.safe_load((cfg.root / "config" / "rag" / f"{cfg.country}.yaml").read_text(encoding="utf-8"))
    clean = cfg.root / "data" / "clean" / cfg.country
    corpus = build_corpus(cfg.root, cfg.country, bulk_dir(cfg.root), s)
    emb = Embedder(s["embedding"])
    vectors = emb.documents(corpus["text"].tolist(), clean / "rag_vectors")
    store = make_store(s, cfg.root, vectors, corpus["kind"].to_numpy(), corpus["doc_id"].tolist())
    return Rag(corpus, vectors, emb, JsonModel(s["llm"], clean / "rag_llm_cache.jsonl"), s, store), s


def evaluate(cfg, rag: Rag, s: dict, name: str) -> None:
    qs, k = yaml.safe_load((cfg.root / s["question_sets"][name]).read_text(encoding="utf-8")), s["search"]["top_k"]
    names = ["keyword", "embedding", "hybrid", "hybrid by type + rerank"]
    found, answers, checked, pool = {n: {} for n in names}, {}, {}, {}
    for i, q in enumerate(qs, 1):
        text, qv = q["question"], rag.embedder.query(q["question"])
        cands = rag.candidates(text, qv)
        best = rag.rerank(text, cands)
        for n, docs in zip(names, (rag.keyword(text, k), rag.vector(qv, k), rag.hybrid(text, qv, k), best)):
            found[n][q["id"]] = [rag.ids[d] for d in docs]
        pool[q["id"]] = [rag.ids[d] for d in cands]
        answers[q["id"]] = rag.answer(text, best)
        checked[q["id"]] = rag.checked_answer(text, best)
        if i % 10 == 0:
            print(f"{i}/{len(qs)} questions", flush=True)
    scores = {n: retrieval_scores(qs, r, k) for n, r in found.items()}
    reach = retrieval_scores(qs, pool, 10**6)["all"]["hit"]
    ans = {"v1": answer_scores(qs, answers), "v2": answer_scores(qs, checked)}
    stopped = Counter(a["stopped_by"] for a in checked.values() if a["stopped_by"])
    secs = {t: [r["seconds"] for r in rag.llm.cache.values() if r["task"] == t] for t in ("rerank", "answer", "answer v2", "verify")}
    out = cfg.output_dir / "rag"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"eval_{name}.json").write_text(json.dumps({"models": [s["embedding"]["model"], s["llm"]["model"]], "prompt_version": s["llm"]["prompt_version"],
                                               "retrieval": scores, "candidate_hit": reach, "answers": ans, "v2_stopped_by": stopped}, indent=2), encoding="utf-8")
    # full answers quote complaint text, so they stay in data/clean
    (cfg.root / "data" / "clean" / cfg.country / f"rag_answers_{name}.json").write_text(json.dumps(
        [{**q, "v1": answers[q["id"]], "v2": checked[q["id"]], "documents": found[names[-1]][q["id"]]} for q in qs], indent=1), encoding="utf-8")
    kinds = ["report", "recall", "complaint", "all"]
    rows = ["| Search | " + " | ".join(f"{g} (n={scores[names[0]][g]['n']})" for g in kinds) + " | MRR |", "| --- " * (len(kinds) + 2) + "|"]
    rows += [f"| {n} | " + " | ".join(f"{scores[n][g]['hit'] * 100:.0f}%" for g in kinds) + f" | {scores[n]['all']['mrr']:.2f} |" for n in names]
    facts = [("Answered, of the answerable questions", "answered", "answerable"), ("Expected fact present (reports and recalls)", "fact_correct", "fact_questions"),
             ("Cited a right document", "cited_relevant", "answerable"), ("Answers with a number missing from the cited documents", "unsupported_numbers", "answered"),
             ("Declined when the documents hold no answer", "declined", "unanswerable")]
    lines = [f"# Stage 2: question answering with sources ({name} questions)", "",
             f"{len(rag.ids):,} documents. {len(qs)} questions written by an AI assistant, not checked by a person.", "",
             f"## Search: share of questions with a right document in the top {k}", "", *rows, "",
             f"The candidates passed to the reranker contain a right document for {reach * 100:.0f}% of questions, so reranking cannot do better than that.",
             "Only one complaint counts as right for a complaint question even if others fit, so those scores are probably too low.", "",
             "## Answers", "",
             "v1 asks for citations only. v2 must quote its evidence and pass a second check.", "",
             "| Measure | v1 | v2 |", "| --- | --- | --- |",
             *[f"| {label} | {ans['v1'][x]} of {ans['v1'][n]} | {ans['v2'][x]} of {ans['v2'][n]} |" for label, x, n in facts], "",
             "v2 gave no answer because of: " + (", ".join(f"{k} {v}" for k, v in stopped.most_common()) or "nothing") + ".",
             "These checks do not tell whether an answer is true. That needs reading; see `findings.md`.", "",
             "Median seconds per question: " + ", ".join(f"{t} {statistics.median(v):.1f}" for t, v in secs.items() if v) + ".", ""]
    (out / f"results_{name}.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 2: cited answers from complaints, recalls and reports.")
    ap.add_argument("--country", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--eval", metavar="SET", help="question set named in the config, such as dev or test")
    g.add_argument("--ask")
    args = ap.parse_args(argv)
    cfg = load_config(args.country.upper())
    try:
        rag, s = load_rag(cfg)
        if args.eval:
            evaluate(cfg, rag, s, args.eval)
        else:
            a = rag.ask(args.ask)
            print(a["answer"] + ("\nSources: " + ", ".join(a["citations"]) if a["answerable"] else "\n(not answerable from the documents)"))
            if a["unsupported_numbers"]:
                print("Warning, numbers not found in the sources:", ", ".join(a["unsupported_numbers"]))
    except (OSError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
