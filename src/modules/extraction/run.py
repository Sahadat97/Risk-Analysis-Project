"""Stage 1A.  python -m src.modules.extraction.run --country DE --step eda|score|price

Needs the pipeline's cleaned listings, and for score/price a running Ollama server.
Writes aggregates only to <output_dir>/extraction/ (no listing text, because of the data licence).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import openpyxl
import pandas as pd
import yaml

from src.modules.residual_value.features import prepare
from src.pipeline.config import load_config
from src.pipeline.dq_log import DataQualityLog

from .evaluate import score
from .extract import FIELDS, OllamaExtractor, rule_extract
from .price import compare, cv_errors


def _md(rows: list[list]) -> str:
    out = ["| " + " | ".join(map(str, rows[0])) + " |", "| " + " | ".join("---" for _ in rows[0]) + " |"]
    return "\n".join(out + ["| " + " | ".join(map(str, r)) + " |" for r in rows[1:]])


def _listings(cfg) -> pd.DataFrame:
    params = cfg.modules["residual_value"]
    path = cfg.root / "data" / "clean" / cfg.country / f"{params['dataset']}.parquet"
    df = pd.read_parquet(path)
    if "description" not in df.columns:
        raise FileNotFoundError(f"{path} has no description column. Run: python -m src.pipeline.run --country {cfg.country}")
    return prepare(df, params, DataQualityLog())


def eda(cfg, s: dict, out: Path) -> None:
    df = _listings(cfg)
    text = df["description"].fillna("").str.strip()
    rules = df_rules = pd.DataFrame([rule_extract(t, s["rules"]) for t in text], index=df.index)
    length = text.str.len()
    stats = {"listings": len(df), "empty_share": float((length == 0).mean()), "median_chars": float(length.median()),
             "p90_chars": float(length.quantile(0.9)), "max_chars": int(length.max()), "unique_share": float(text.nunique() / len(df))}
    shares = {f: (rules[f] != {"trim": "unknown", "hybrid_type": "none"}.get(f, "unknown")) for f in FIELDS}
    by_fuel = pd.DataFrame(shares).groupby(df["fuel_type"]).mean()
    hybrid = df_rules[df["fuel_type"] == "hybrid"]["hybrid_type"].value_counts(normalize=True)
    fig, ax = plt.subplots(figsize=(7, 3.2))
    ax.hist(length, bins=40, color="#2F6F8F")
    ax.set_xlabel("Characters in description")
    ax.set_ylabel("Listings")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "description_length.png", dpi=150)
    plt.close(fig)
    lines = ["# EDA: listing description text", "", f"{stats['listings']:,} cleaned listings. Counts below come from keyword rules, not from the model.", "",
             _md([["Measure", "Value"], ["Empty descriptions", f"{stats['empty_share'] * 100:.2f}%"],
                  ["Median length (characters)", f"{stats['median_chars']:.0f}"], ["90th percentile length", f"{stats['p90_chars']:.0f}"],
                  ["Longest", stats["max_chars"]], ["Distinct texts / listings", f"{stats['unique_share'] * 100:.0f}%"]]), "",
             "## Share of descriptions where the rules find something, by fuel type", "",
             _md([["Fuel"] + list(by_fuel.columns)] + [[f] + [f"{v * 100:.1f}%" for v in r] for f, r in by_fuel.iterrows()]), "",
             "## What hybrid listings say about the hybrid kind", "",
             _md([["Kind", "Share of hybrid listings"]] + [[k, f"{v * 100:.1f}%"] for k, v in hybrid.items()]), "",
             "## Limits", "", "- Descriptions are short seller headlines, so most details are simply not stated.",
             "- The trim list is hand-written and incomplete.", ""]
    (out / "eda.md").write_text("\n".join(lines), encoding="utf-8")


def read_labels(path: Path) -> tuple[list[str], list[dict]]:
    ws = openpyxl.load_workbook(path, read_only=True)["Labels"]
    head = [c for c in next(ws.iter_rows(values_only=True))]
    rows = [dict(zip(head, r)) for r in ws.iter_rows(min_row=2, values_only=True) if r[0] is not None]
    return [str(r["offer_description"]) for r in rows], [{f: r[f] for f in FIELDS} for r in rows]


def score_step(cfg, s: dict, out: Path, ex) -> None:
    texts, truth = read_labels(cfg.root / s["labels"])
    replies = [ex(t) for t in texts]
    results = {"rules": score(truth, [rule_extract(t, s["rules"]) for t in texts]),
               s["model"]: score(truth, [r["answer"] for r in replies])}
    secs = [r["seconds"] for r in replies]
    run = {"model": s["model"], "prompt_version": s["prompt_version"], "rows": len(texts),
           "invalid_replies": sum(r["answer"] is None for r in replies), "median_seconds": statistics.median(secs),
           "p95_seconds": sorted(secs)[int(0.95 * (len(secs) - 1))],
           "tokens_in": sum(r["tokens_in"] or 0 for r in replies), "tokens_out": sum(r["tokens_out"] or 0 for r in replies)}
    (out / "scores.json").write_text(json.dumps({"run": run, "scores": results}, indent=2), encoding="utf-8")
    pc = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"
    table = [["Field", "Extractor", "Accuracy", "Precision", "Recall", "Rows with a value", "Accuracy if always empty"]]
    for field in FIELDS:
        for name, rows in results.items():
            r = next(x for x in rows if x["field"] == field)
            extra = f" ({pc(r['partial_accuracy'])} partial)" if r["partial_accuracy"] is not None else ""
            table.append([field, name, pc(r["accuracy"]) + extra, pc(r["precision"]), pc(r["recall"]), r["n_labelled"], pc(r["always_empty_accuracy"])])
    lines = ["# Extraction: agreement with the labels", "",
             f"{len(texts)} random listings. **The labels were written by an AI assistant and not checked by a person**, so this is agreement, not accuracy.",
             "The keyword fields of the labels were also cross-checked with keyword patterns, which favours the rule baseline on those fields.", "",
             _md(table), "",
             f"Model run: prompt {run['prompt_version']}, {run['invalid_replies']} invalid replies, median {run['median_seconds']:.1f} s per listing "
             f"(95th percentile {run['p95_seconds']:.1f} s), {run['tokens_in']:,} tokens in and {run['tokens_out']:,} out.", "",
             "Fields with only a handful of labelled rows cannot be judged.", ""]
    (out / "scores.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def price_step(cfg, s: dict, out: Path, ex) -> None:
    df = _listings(cfg)
    df = df[df["description"].fillna("").str.strip() != ""]
    labelled = set(read_labels(cfg.root / s["labels"])[0])
    sample = df[~df["description"].isin(labelled)].sample(s["price_sample"], random_state=s["seed"])
    start, replies = time.time(), []
    for i, text in enumerate(sample["description"], 1):
        replies.append(ex(text.strip()))
        if i % 100 == 0:
            print(f"{i}/{len(sample)} listings, {(time.time() - start) / 60:.0f} min", flush=True)
    ok = [r["answer"] is not None for r in replies]
    sample = sample[ok]
    llm = pd.DataFrame([r["answer"] for r in replies if r["answer"] is not None], index=sample.index)
    rules = pd.DataFrame([rule_extract(t, s["rules"]) for t in sample["description"]], index=sample.index)
    base = cv_errors(sample, None, s["seed"])
    res = {"n": len(sample), "invalid_replies": len(ok) - len(sample), "base_median_ape": float(pd.Series(base).median()),
           "rules": compare(base, cv_errors(sample, rules, s["seed"]), s["seed"]),
           "llm": compare(base, cv_errors(sample, llm, s["seed"]), s["seed"])}
    full_base = cv_errors(df, None, s["seed"])
    full_rules = pd.DataFrame([rule_extract(t, s["rules"]) for t in df["description"]], index=df.index)
    res["full"] = {"n": len(df), "base_median_ape": float(pd.Series(full_base).median()),
                   "rules": compare(full_base, cv_errors(df, full_rules, s["seed"]), s["seed"], n_boot=200)}
    (out / "price.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    row = lambda label, n, base_ape, c: [label, f"{n:,}", f"{base_ape * 100:.2f}%", f"{c['median_ape'] * 100:.2f}%",
                                         f"{c['change_points']:+.2f} ({c['low']:+.2f} to {c['high']:+.2f})"]
    lines = ["# Do the extracted fields lower price error?", "",
             "5-fold cross-validation of a boosting model on the same rows. Change is in percentage points of median error; negative is better.", "",
             _md([["Fields added", "Listings", "Error without", "Error with", "Change (95% interval)"],
                  row(s["model"], res["n"], res["base_median_ape"], res["llm"]),
                  row("keyword rules", res["n"], res["base_median_ape"], res["rules"]),
                  row("keyword rules, all listings", res["full"]["n"], res["full"]["base_median_ape"], res["full"]["rules"])]), "",
             "An interval that includes zero means no clear effect. Errors on a small sample are higher than Module 1's, which trains on far more rows.", ""]
    (out / "price.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 1A: fields from listing text.")
    ap.add_argument("--country", required=True)
    ap.add_argument("--step", required=True, choices=["eda", "score", "price"])
    args = ap.parse_args(argv)
    cfg = load_config(args.country.upper())
    s = yaml.safe_load((cfg.root / "config" / "extraction" / f"{cfg.country}.yaml").read_text(encoding="utf-8"))
    out = cfg.output_dir / "extraction"
    out.mkdir(parents=True, exist_ok=True)
    try:
        if args.step == "eda":
            eda(cfg, s, out)
            print((out / "eda.md").read_text())
        else:
            ex = OllamaExtractor(s, cfg.root / "data" / "clean" / cfg.country / "llm_extraction_cache.jsonl")
            (score_step if args.step == "score" else price_step)(cfg, s, out, ex)
    except (FileNotFoundError, ConnectionError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
