"""Talk to the agent in the terminal. It pauses to ask what is missing and before it changes the filters.

    python -m src.lang.chat --country DE --thread demo
The conversation is saved after every step. Start it again with the same thread name to continue, even in the middle of a
question. Type "exit" to leave."""
from __future__ import annotations

import argparse
import json

from src.modules.agent.run import build

from .tracing import Trace, add_flag

YES, NO = ("y", "yes"), ("n", "no")


def talk(agent, thread: str, read=input, show=print) -> None:
    waiting = agent.waiting(thread)
    if waiting:
        show(f"[continuing] {waiting['text']}")
    while True:
        approval = waiting and waiting["kind"] == "approval"
        if approval:
            show(f"[suggested filters, not applied yet] {json.dumps(waiting['filters'])}")
        try:
            text = read("Apply these filters? (yes/no) " if approval else "you> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if text.lower() in ("exit", "quit"):
            return
        if not text or (approval and text.lower() not in YES + NO):
            continue
        run = agent.resume(thread, text.lower() in YES if approval else text) if waiting else agent.run(text, thread=thread)
        waiting = run["waiting"]
        if approval:
            show(f"[filters now] {json.dumps(run['filters'])}")
        else:
            show(f"agent> {run['answer']}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--country", required=True)
    p.add_argument("--thread", default="default", help="name of the conversation to start or continue")
    p.add_argument("--version", default="v4")
    add_flag(p)
    a = p.parse_args()
    try:
        trace = Trace(a.trace)
    except KeyError as exc:
        p.error(exc.args[0])
    cfg, agent = build(a.country, version=a.version, engine="graph")
    agent.trace = trace
    agent.save_chats(cfg.root / "data" / "clean" / cfg.country / "agent_chats.sqlite")
    try:
        talk(agent, a.thread)
    finally:
        agent.tools.close()
        trace.close()


if __name__ == "__main__":
    main()
