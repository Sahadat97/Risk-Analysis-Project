"""Calls to the local model that must return JSON. Replies are cached and timed."""
from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from pathlib import Path


class JsonModel:
    def __init__(self, settings: dict, cache: Path, send=None):
        self.s, self.path, self.send = settings, cache, send or self._send
        self.cache = {}
        if cache.exists():
            for line in cache.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self.cache[row["key"]] = row

    def _send(self, body: dict) -> dict:
        req = urllib.request.Request(self.s["ollama_url"] + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)

    def ask(self, task: str, system: str, user: str, schema: dict) -> dict:
        """Returns {data, seconds, error}; data is None if the reply was not valid JSON with the required keys."""
        key = hashlib.sha256("\x00".join([self.s["model"], self.s["prompt_version"], str(self.s["num_ctx"]), system, user, json.dumps(schema)]).encode()).hexdigest()[:24]
        if key in self.cache:
            return self.cache[key]
        start = time.time()
        reply = self.send({"model": self.s["model"], "stream": False, "think": False, "format": schema, "keep_alive": "15m",
                           "options": {"temperature": 0, "seed": self.s["seed"], "num_ctx": self.s["num_ctx"], "num_predict": 700},
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        row = {"key": key, "task": task, "seconds": round(time.time() - start, 2), "tokens_in": reply.get("prompt_eval_count"),
               "tokens_out": reply.get("eval_count"), "data": None, "error": None}
        try:
            data = json.loads(reply["message"]["content"])
            missing = [k for k in schema["required"] if k not in data]
            if missing:
                raise ValueError(f"missing {missing}")
            row["data"] = data
        except (ValueError, KeyError, TypeError) as exc:
            row["error"] = str(exc)[:200]
        self.cache[key] = row
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        return row
