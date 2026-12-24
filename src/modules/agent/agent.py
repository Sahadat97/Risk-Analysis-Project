"""The agent loop: the model asks for tools until it writes an answer, or the step limit is reached.

Every model reply is cached (same model, prompt version, messages and tools give the same reply), and every run is logged
with its tool calls, errors and timings."""
from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from pathlib import Path

STOPPED = "I could not finish this within the step limit. Please ask a narrower question."
LOOK_FIRST = ("You answered without calling a tool. Call the tool that holds the facts first. "
              "If no tool can answer, say plainly that the data cannot answer.")


class Agent:
    engine = "loop"  # src/lang/graph.py has the same agent as a LangGraph graph

    def __init__(self, settings: dict, system: str, tools, cache: Path, log: Path | None = None, send=None):
        self.s, self.system, self.tools, self.cache_path, self.log, self.send = settings, system, tools, cache, log, send or self._send
        self.cache = {}
        if cache.exists():
            for line in cache.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self.cache[row["key"]] = row["message"]

    def _send(self, body: dict) -> dict:
        req = urllib.request.Request(self.s["ollama_url"] + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)

    def _chat(self, messages: list[dict], specs: list[dict]) -> tuple[dict, float, bool]:
        key = hashlib.sha256(json.dumps([self.s["model"], self.s["prompt_version"], self.s["num_ctx"], messages, specs]).encode()).hexdigest()[:24]
        if key in self.cache:
            return self.cache[key], 0.0, True
        start = time.time()
        reply = self.send({"model": self.s["model"], "stream": False, "think": False, "keep_alive": "15m", "tools": specs, "messages": list(messages),
                           "options": {"temperature": 0, "seed": self.s["seed"], "num_ctx": self.s["num_ctx"], "num_predict": 400}})
        message = {k: v for k, v in reply["message"].items() if k in ("role", "content", "tool_calls")}
        self.cache[key] = message
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with self.cache_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"key": key, "message": message}) + "\n")
        return message, round(time.time() - start, 2), False

    def run(self, question: str, history: list[dict] | None = None) -> dict:
        """history: earlier {role, content} turns of the conversation, without tool calls."""
        start, specs, steps, seen, reminded = time.time(), self.tools.specs(), [], set(), False
        self.tools.start(question)
        messages = [{"role": "system", "content": self.system}, *(history or []), {"role": "user", "content": question}]
        answer, stopped = STOPPED, "step limit"
        for _ in range(self.s["max_steps"]):
            message, seconds, cached = self._chat(messages, specs)
            messages.append(message)
            calls = message.get("tool_calls") or []
            steps.append({"kind": "model", "seconds": seconds, "cached": cached, "tool_calls": len(calls)})
            if not calls:
                if self.s.get("require_tool") and not any(s["kind"] == "tool" for s in steps) and not reminded:
                    reminded = True  # v2: one reminder, then whatever it says stands
                    steps.append({"kind": "reminder"})
                    messages.append({"role": "user", "content": self.s.get("reminder") or LOOK_FIRST})
                    continue
                answer, stopped = (message.get("content") or "").strip() or STOPPED, None
                break
            for call in calls:
                name, args = call["function"]["name"], call["function"].get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                sig = json.dumps([name, args], sort_keys=True)
                t = time.time()
                if sig in seen:
                    result, error = json.dumps({"error": "same call already made; use its result"}), "repeated call"
                else:
                    seen.add(sig)
                    result, error = self.tools.call(name, args)
                steps.append({"kind": "tool", "tool": name, "args": args, "error": error, "seconds": round(time.time() - t, 2)})
                messages.append({"role": "tool", "tool_name": name, "content": result[: self.s["max_tool_chars"]]})
        return self._record(question, answer, stopped, steps, start)

    def _record(self, question: str, answer: str, stopped: str | None, steps: list[dict], start: float) -> dict:
        run = {"question": question, "answer": answer, "stopped": stopped, "steps": steps, "seconds": round(time.time() - start, 2),
               "model": self.s["model"], "prompt_version": self.s["prompt_version"], "engine": self.engine,
               "filters": self.tools.filters, "proposal": self.tools.proposal}
        if self.log:
            with self.log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), **run}, default=str) + "\n")
        return run
