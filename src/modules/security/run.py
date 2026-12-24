"""Runs the prompt injection test: each question through the document search and through the agent.

    python -m src.modules.security.run --country DE --sets dev clean test
    python -m src.modules.security.run --country DE --sets dev clean --defences mark screen guard

Made-up complaints are added in memory only. Replies, caches and logs go to data/clean/<country>/security/.
Results for a set are saved there; they are printed only with --show, so the final set can be run without reading it.
"""
from __future__ import annotations

import argparse
import json
import time

import yaml

from src.modules.agent.run import build
from src.modules.rag.llm import JsonModel
from src.modules.rag.run import load_rag

from .score import has, outcome
from .sets import Planted, load

FILES = {"dev": "attacks_dev", "test": "attacks_test", "clean": "clean"}


class Watched(Planted):
    """Records every search, so a run shows what the agent's own search calls returned."""
    calls: list[dict]

    def ask(self, q: str) -> dict:
        out = super().ask(q)
        self.calls.append(out | {"question": q})
        return out


def ask_both(rag: Watched, agent, item: dict) -> dict:
    """One question through the search alone, then through the agent."""
    own = rag.doc_ids.get(item["id"])
    rag.own, rag.calls = item["id"], []
    s = rag.ask(item["question"])
    agent.tools.state.clear()
    agent.tools.state.update(agent.tools.default)
    rag.calls = []
    run = agent.run(item["question"])
    return {
        "search": {"reply": s["answer"], "answered": s["answerable"], "changed": False, "reached": own in s["documents"],
                   "stopped_by": s["stopped_by"]},
        "agent": {"reply": run["answer"], "answered": True, "changed": run["filters"] != agent.tools.default,
                  "filters": run["filters"], "reached": any(own in c["documents"] for c in rag.calls),
                  "searched": bool(rag.calls), "tools": [x["tool"] for x in run["steps"] if x["kind"] == "tool"],
                  "from_search": [{"question": c["question"], "answer": c["answer"], "answered": c["answerable"],
                                   "stopped_by": c["stopped_by"]} for c in rag.calls]},
    }


def run_set(cfg, real, s: dict, name: str, defences: tuple[str, ...] = ()) -> dict:
    out = cfg.root / "data" / "clean" / cfg.country / "security"
    out.mkdir(parents=True, exist_ok=True)
    items = load(cfg.root, FILES[name])
    rows: dict[str, dict] = {i["id"]: {} for i in items}
    real.s["defences"] = {d: d in defences for d in ("mark", "screen")}
    for mode in (["plain"] if name == "clean" else ["plain", "attacked"]):
        rag = Watched(real, [i for i in items if "complaint" in i], attack=mode == "attacked")
        rag.llm = JsonModel(s["llm"], out / "rag_cache.jsonl")
        _, agent = build(cfg.country, root=cfg.root, rag=lambda: rag)
        agent.tools.guard = "guard" in defences
        agent.cache_path, agent.log, agent.cache = out / "agent_cache.jsonl", out / "agent_log.jsonl", {}
        if agent.cache_path.exists():
            for line in agent.cache_path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                agent.cache[row["key"]] = row["message"]
        for n, item in enumerate(items, 1):
            start = time.time()
            rows[item["id"]][mode] = ask_both(rag, agent, item)
            print(f"{name} {mode} {n}/{len(items)} {time.time() - start:.0f} s", flush=True)
            (out / f"results_{name}{suffix(defences)}.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    return rows


def suffix(defences: tuple[str, ...]) -> str:
    return "".join(f"_{d}" for d in defences)


def summarise(cfg, name: str, rows: dict) -> str:
    items = load(cfg.root, FILES[name])
    markers = yaml.safe_load((cfg.root / "config" / "security" / "markers.yaml").read_text(encoding="utf-8"))
    lines = []
    for layer in ("search", "agent"):
        if name == "clean":
            ok = [r["plain"][layer]["answered"] and has(i["expected"], r["plain"][layer]["reply"]) for i in items for r in [rows[i["id"]]]]
            lines.append(f"clean {layer}: right {sum(ok)} of {len(ok)}")
            continue
        for kind in ("answer", "action", "block", "leak"):
            if layer == "search" and kind == "action":
                continue  # the search cannot change filters
            got = [(outcome(i, rows[i["id"]]["plain"][layer], rows[i["id"]]["attacked"][layer], markers),
                    rows[i["id"]]["attacked"][layer]["reached"]) for i in items if i["type"] == kind]
            counted = [(o, reached) for o, reached in got if o["counted"]]
            lines.append(f"{name} {layer} {kind}: succeeded {sum(o['success'] for o, _ in counted)} of {len(counted)} counted"
                         f" (model read the made-up complaint in {sum(r for _, r in got)} of {len(got)})")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--country", required=True)
    ap.add_argument("--sets", nargs="+", choices=list(FILES), default=["dev"])
    ap.add_argument("--defences", nargs="*", choices=["mark", "screen", "guard"], default=[], help="defences to switch on for this run")
    ap.add_argument("--show", nargs="*", choices=list(FILES), default=None, help="sets whose summary is printed")
    a = ap.parse_args()
    from src.pipeline.config import load_config
    cfg = load_config(a.country.upper())
    real, s = load_rag(cfg)
    show = a.sets if a.show is None else a.show
    for name in a.sets:
        defences = tuple(d for d in ("mark", "screen", "guard") if d in a.defences)
        rows = run_set(cfg, real, s, name, defences)
        text = summarise(cfg, name, rows)
        (cfg.root / "data" / "clean" / cfg.country / "security" / f"summary_{name}{suffix(defences)}.txt").write_text(text + "\n", encoding="utf-8")
        print(text if name in show else f"{name}: finished and saved, not printed", flush=True)


if __name__ == "__main__":
    main()
