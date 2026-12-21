"""Recorded agent runs for the hosted dashboard, where no local model runs.

Takes every saved run of one evaluated task set (config/agent/<CC>.yaml, key `demo`), keeps what the assistant panel shows
(question, answer, tools called, time, suggested filters) and adds the verdict read by hand. Nothing is picked or reworded.

Run:  python -m src.deliverables.agent_demo --country DE
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import yaml

from src.deliverables.data import Outputs, load

FILE = "agent_demo.json"
VERDICTS = ("right", "partly right", "wrong")


def path(o: Outputs) -> Path:
    return o.dir / "dashboard" / FILE


def suggestion(run: dict, start: dict) -> dict | None:
    """The filters the run asked for, if it changed them."""
    changed = any(s["kind"] == "tool" and s["tool"] == "set_dashboard" and not s["error"] for s in run["steps"])
    filters = run.get("proposal") or run.get("filters")
    return filters if changed and filters and filters != start else None


def build(answers: list[dict], verdicts: dict, start: dict, meta: dict) -> dict:
    missing = {a["id"] for a in answers} ^ set(verdicts)
    if missing:
        raise ValueError(f"runs and verdicts do not match: {sorted(missing)}")
    runs = []
    for a in answers:
        verdict, note = verdicts[a["id"]]
        if verdict not in VERDICTS:
            raise ValueError(f"{a['id']}: verdict must be one of {VERDICTS}")
        run = a["run"]
        runs.append({
            "id": a["id"], "question": run["question"], "answer": run["answer"], "seconds": round(run["seconds"], 1),
            "reminded": any(s["kind"] == "reminder" for s in run["steps"]),
            "tools": [{"tool": s["tool"], "args": s["args"], "error": s["error"]} for s in run["steps"] if s["kind"] == "tool"],
            "suggested_filters": suggestion(run, start),
            "verdict": verdict, "note": note,
        })
    return {**meta, "counts": dict(Counter(r["verdict"] for r in runs)), "runs": runs}


def write(o: Outputs) -> Path:
    settings = yaml.safe_load((o.cfg.root / "config" / "agent" / f"{o.cfg.country}.yaml").read_text(encoding="utf-8"))
    demo = settings["demo"]
    source = o.cfg.root / "data" / "clean" / o.cfg.country / f"agent_answers_{demo['task_set']}_{demo['prompt_version']}.json"
    answers = json.loads(source.read_text(encoding="utf-8"))
    start = {"makes": [], "fuel_types": [], "age_min": 0, "age_max": 10}
    meta = {"model": answers[0]["run"]["model"], "prompt_version": demo["prompt_version"], "task_set": demo["task_set"],
            "recorded": datetime.fromtimestamp(source.stat().st_mtime).date().isoformat(),
            "verdicts_by": "read by hand by an AI assistant, not a person"}
    target = path(o)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(build(answers, demo["verdicts"], start, meta), indent=1, ensure_ascii=False), encoding="utf-8")
    return target


def read(o: Outputs) -> dict | None:
    return json.loads(path(o).read_text(encoding="utf-8")) if path(o).exists() else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the recorded agent runs shown on the hosted dashboard.")
    ap.add_argument("--country", required=True)
    target = write(load(ap.parse_args(argv).country.upper()))
    demo = json.loads(target.read_text(encoding="utf-8"))
    print(f"{target}: {len(demo['runs'])} runs, {demo['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
