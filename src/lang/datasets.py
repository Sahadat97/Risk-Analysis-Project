"""Uploads the project's task and question sets to LangSmith as datasets, to compare runs there.

    python -m src.lang.datasets --country DE                              lists the sets
    python -m src.lang.datasets --country DE --set agent/test3            shows what would be sent
    python -m src.lang.datasets --country DE --set agent/test3 --send     sends it
The dataset's name holds the file's fingerprint: a changed file becomes a new dataset, and the same file is not sent twice."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from pathlib import Path

import yaml

from src.pipeline.config import load_config

INPUTS = ("task", "question", "history", "start", "reply")  # what the system is given; the rest of a row is for scoring
NOTE = "Written by an AI assistant, not checked by a person."


def sets(cfg) -> dict[str, Path]:
    """{"agent/test3": path, "rag/test": path, ...} from the two config files."""
    out = {}
    for kind, key in (("agent", "task_sets"), ("rag", "question_sets")):
        s = yaml.safe_load((cfg.root / "config" / kind / f"{cfg.country}.yaml").read_text(encoding="utf-8"))
        out |= {f"{kind}/{name}": cfg.root / path for name, path in s[key].items()}
    return out


def dataset(name: str, path: Path) -> tuple[str, list[dict]]:
    """The dataset's name and its examples."""
    raw = path.read_bytes()
    title = f"fleetrisk-{name.replace('/', '-')}-{hashlib.sha256(raw).hexdigest()[:8]}"
    examples = [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{title}/{r['id']}")), "inputs": {k: v for k, v in r.items() if k in INPUTS},
                 "outputs": {k: v for k, v in r.items() if k not in INPUTS and k != "id"},
                 "metadata": {"row": r["id"], "group": r["id"].split("-")[0]}} for r in yaml.safe_load(raw)]
    return title, examples


def send(client, title: str, examples: list[dict]) -> int:
    """Returns how many examples were sent; 0 if LangSmith already has them all."""
    if client.has_dataset(dataset_name=title):
        d = client.read_dataset(dataset_name=title)
        have = {str(e.id) for e in client.list_examples(dataset_id=d.id)}  # an earlier upload may have stopped half way
    else:
        d, have = client.create_dataset(title, description=NOTE), set()
    missing = [e for e in examples if e["id"] not in have]
    if missing:
        client.create_examples(dataset_id=d.id, examples=missing)
    return len(missing)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--country", required=True)
    p.add_argument("--set", dest="name", help="such as agent/test3 or rag/test")
    p.add_argument("--send", action="store_true", help="send it to LangSmith; without this nothing leaves the computer")
    a = p.parse_args()
    every = sets(load_config(a.country))
    if a.name is None:
        if a.send:
            sys.exit("Name one set with --set")
        print("\n".join(every))
        return
    if a.name not in every:
        sys.exit(f"Unknown set {a.name!r}: use {', '.join(every)}")
    title, examples = dataset(a.name, every[a.name])
    if not a.send:
        print(f"{title}: {len(examples)} examples, nothing sent. The first one:\n{json.dumps(examples[0], indent=2, ensure_ascii=False)}")
        return
    from src.lang.tracing import Trace
    try:
        trace = Trace("full")
    except KeyError as exc:
        sys.exit(exc.args[0])
    print(f"{title}: sent {send(trace.client, title, examples)} of {len(examples)} examples")
    trace.close()


if __name__ == "__main__":
    main()
