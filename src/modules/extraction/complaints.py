"""Stage 1B.  python -m src.modules.extraction.complaints --country DE

Reads the failed part and four yes/no facts from complaint text with keyword rules and with a local LLM, scores both against
labelled rows, and compares the text with NHTSA's own codes. Needs Module 2's database and a running Ollama server.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys

import openpyxl
import pandas as pd
import yaml

from src.modules.service_risk.components import component_groups
from src.modules.service_risk.fetch import bulk_dir
from src.pipeline.config import load_config

from .complaints_data import load_complaint_text
from .evaluate import score
from .extract import OllamaExtractor
from .run import _md

FLAGS = ("lost_power", "fire_smoke", "crash", "recall_wait")
EMPTIES = {"part": "unclear", **{f: "no" for f in FLAGS}}


def schema(parts: list[str]) -> dict:
    props = {"part": {"type": "string", "enum": parts}, **{f: {"type": "string", "enum": ["yes", "no"]} for f in FLAGS}}
    return {"type": "object", "required": list(props), "properties": props}


def cleaner(parts: list[str]):
    allowed = {k: v["enum"] for k, v in schema(parts)["properties"].items()}

    def clean(raw: str) -> dict:
        data = json.loads(raw)
        for key, values in allowed.items():
            if not isinstance(data, dict) or data.get(key) not in values:
                raise ValueError(f"bad value for {key}")
        return {k: data[k] for k in allowed}
    return clean


def rule_complaint(text: str, rules: dict) -> dict:
    hits = {part: len(re.findall(pattern, text, re.I)) for part, pattern in rules["part"].items()}
    best = max(hits, key=hits.get)
    return {"part": best if hits[best] else "unclear", **{f: "yes" if re.search(rules[f], text, re.I) else "no" for f in FLAGS}}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a share."""
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 1B: fields from complaint text.")
    ap.add_argument("--country", required=True)
    args = ap.parse_args(argv)
    cfg = load_config(args.country.upper())
    s = yaml.safe_load((cfg.root / "config" / "extraction" / "complaints.yaml").read_text(encoding="utf-8"))
    clean_dir, out = cfg.root / "data" / "clean" / cfg.country, cfg.output_dir / "extraction"
    out.mkdir(parents=True, exist_ok=True)
    try:
        c = load_complaint_text(clean_dir / "service_risk.sqlite", bulk_dir(cfg.root), clean_dir / "complaint_text.parquet")
        ws = openpyxl.load_workbook(cfg.root / s["labels"], read_only=True)["Labels"]
        it = ws.iter_rows(values_only=True)
        head = next(it)
        lab = pd.DataFrame([dict(zip(head, r)) for r in it if r[0] is not None])
        ex = OllamaExtractor(s, clean_dir / "llm_complaints_cache.jsonl", schema=schema(s["parts"]), clean=cleaner(s["parts"]))
        replies = [ex(t) for t in lab["text"]]
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    truth = lab[list(EMPTIES)].to_dict("records")
    preds = {"rules": [rule_complaint(t, s["rules"]) for t in lab["text"]], s["model"]: [r["answer"] for r in replies]}
    results = {name: score(truth, p, EMPTIES) for name, p in preds.items()}
    is_ev = lab["sample"].eq("electric").tolist()
    part_acc = {name: {grp: statistics.mean(p is not None and p["part"] == t["part"] for t, p, e in zip(truth, pr, is_ev) if e == flag)
                       for grp, flag in (("all models", False), ("electric", True))} for name, pr in preds.items()}

    # Text against NHTSA's own codes
    codes = c.set_index(c["odi_number"].astype(str))
    lab = lab.join(codes[["components", "fire", "crash"]].rename(columns={"fire": "nhtsa_fire", "crash": "nhtsa_crash"}), on="odi_number")
    flag_rows = [["Fact", "Text says yes", "NHTSA says yes", "Both", "Only in text", "Only in NHTSA"]]
    for f, n in (("crash", "nhtsa_crash"), ("fire_smoke", "nhtsa_fire")):
        a, b = lab[f].eq("yes"), lab[n].astype(bool)
        flag_rows.append([f, a.sum(), b.sum(), (a & b).sum(), (a & ~b).sum(), (~a & b).sum()])
    groups = lab["components"].map(component_groups)
    part_rows = [["Part in the text (labels)", "Complaints", "NHTSA code groups on those complaints"]]
    for part, idx in lab.groupby("part").groups.items():
        counts = pd.Series([g for i in idx for g in groups[i]]).value_counts()
        part_rows.append([part, len(idx), ", ".join(f"{k} {v}" for k, v in counts.head(4).items())])

    ev_lab = lab[lab["sample"] == "electric"]
    ev_all = c[c["model_key"].isin(s["electric_models"])]
    ev_rule = pd.Series([rule_complaint(t, s["rules"])["part"] for t in ev_all["text"]], index=ev_all.index)
    k = int((ev_lab["part"] == "high_voltage_battery").sum())
    lo, hi = wilson(k, len(ev_lab))
    hv_coded = int(ev_all["components"].map(lambda x: "hybrid_ev_propulsion" in component_groups(x)).sum())
    secs = [r["seconds"] for r in replies]
    stats = {"rows": len(lab), "model": s["model"], "prompt_version": s["prompt_version"], "invalid": sum(r["answer"] is None for r in replies),
             "median_seconds": statistics.median(secs), "part_accuracy": part_acc,
             "ev_labelled_battery": [k, len(ev_lab), lo, hi], "ev_rule_battery": [int((ev_rule == "high_voltage_battery").sum()), len(ev_all)],
             "ev_coded_propulsion": hv_coded, "ev_rule_parts": ev_rule.value_counts().to_dict(), "scores": results}
    (out / "complaints.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")

    pc = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"
    table = [["Field", "Extractor", "Agreement", "Precision", "Recall", "Rows with a value"]]
    for field in EMPTIES:
        for name, rows in results.items():
            r = next(x for x in rows if x["field"] == field)
            table.append([field, name, pc(r["accuracy"]), pc(r["precision"]), pc(r["recall"]), r["n_labelled"]])
    lines = ["# Stage 1B: reading NHTSA complaint text", "",
             f"{len(lab)} complaints: 60 random from all models and 60 random from the electric models.",
             "**Labels were written by an AI assistant without seeing the NHTSA codes, and not checked by a person.** Scores are agreement, not accuracy.",
             "The part list, the keywords and the prompt were written after reading these same complaints, so scores on new complaints would probably be lower.", "",
             "## Agreement with the labels", "", _md(table), "",
             _md([["Main part", "All models", "Electric models"]] + [[n, pc(v["all models"]), pc(v["electric"])] for n, v in part_acc.items()]), "",
             f"Model: prompt {s['prompt_version']}, {stats['invalid']} invalid replies, median {stats['median_seconds']:.1f} s per complaint "
             "(another job was using the model at the same time).", "",
             "## Crash and fire: text against NHTSA's flags", "", _md(flag_rows), "",
             "## Main part in the text against NHTSA's codes", "", _md(part_rows), "",
             "## Drive battery and charging on electric models", "",
             f"- Labels: {k} of {len(ev_lab)} electric-model complaints ({pc(k / len(ev_lab))}, 95% interval {pc(lo)} to {pc(hi)}).",
             f"- Keyword rules over all {len(ev_all):,}: {stats['ev_rule_battery'][0]:,} ({pc(stats['ev_rule_battery'][0] / len(ev_all))}).",
             f"- NHTSA codes naming electric or hybrid propulsion: {hv_coded:,}.", "",
             "Complaints are unverified owner reports. Some describe salvage-yard cars seen by third parties, not the writer's own car.", ""]
    (out / "complaints.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
