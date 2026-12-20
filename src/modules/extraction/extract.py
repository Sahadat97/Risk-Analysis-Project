"""Two extractors with the same output: a keyword baseline and a local LLM served by Ollama."""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path

FIELDS = ("trim", "all_wheel", "hybrid_type", "warranty", "damage")
ALLOWED = {"all_wheel": ["yes", "unknown"], "hybrid_type": ["plug-in", "full", "mild", "unclear", "none"],
           "warranty": ["yes", "unknown"], "damage": ["yes", "no", "unknown"]}
SCHEMA = {"type": "object", "required": list(FIELDS),
          "properties": {"trim": {"type": "string"}, **{k: {"type": "string", "enum": v} for k, v in ALLOWED.items()}}}


def rule_extract(text: str, rules: dict) -> dict:
    found = lambda pattern: re.search(pattern, text, re.I) is not None
    trim = "unknown"
    for name in sorted(rules["trims"], key=len, reverse=True):
        m = re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text, re.I)
        if m:
            trim = m.group(0)
            break
    return {"trim": trim,
            "all_wheel": "yes" if found(rules["all_wheel"]) else "unknown",
            "hybrid_type": next((k for k, p in rules["hybrid_type"].items() if found(p)), "none"),
            "warranty": "yes" if found(rules["warranty"]) else "unknown",
            "damage": "yes" if found(rules["damage_yes"]) else "no" if found(rules["damage_no"]) else "unknown"}


def clean_answer(raw: str) -> dict:
    """Parse and validate a model reply. Raises ValueError rather than guessing."""
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("trim"), str):
        raise ValueError("no trim text")
    for key, values in ALLOWED.items():
        if data.get(key) not in values:
            raise ValueError(f"{key}={data.get(key)!r}")
    data["trim"] = data["trim"].strip() or "unknown"
    return {k: data[k] for k in FIELDS}


class OllamaExtractor:
    """One call per description. Replies are cached, so a stopped run resumes where it left off."""

    def __init__(self, settings: dict, cache: Path, send=None, schema: dict = SCHEMA, clean=clean_answer):
        self.s, self.cache_path, self.send = settings, cache, send or self._send
        self.schema, self.clean = schema, clean
        self.cache: dict[str, dict] = {}
        if cache.exists():
            for line in cache.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self.cache[row["key"]] = row

    def _key(self, text: str) -> str:
        parts = [self.s["model"], self.s["prompt_version"], self.s["prompt"], text]
        return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:24]

    def _send(self, body: dict) -> dict:
        req = urllib.request.Request(self.s["ollama_url"] + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)

    def __call__(self, text: str) -> dict:
        """Returns {answer, seconds, tokens_in, tokens_out, error}; answer is None if the reply was invalid."""
        key = self._key(text)
        if key in self.cache:
            return self.cache[key]
        body = {"model": self.s["model"], "stream": False, "think": False, "format": self.schema, "keep_alive": "15m",
                "options": {"temperature": 0, "seed": self.s["seed"], "num_ctx": 2048, "num_predict": 200},
                "messages": [{"role": "system", "content": self.s["prompt"]}, {"role": "user", "content": text}]}
        start = time.time()
        reply = self.send(body)
        row = {"key": key, "seconds": round(time.time() - start, 3), "tokens_in": reply.get("prompt_eval_count"),
               "tokens_out": reply.get("eval_count"), "answer": None, "error": None}
        try:
            row["answer"] = self.clean(reply["message"]["content"])
        except (ValueError, KeyError) as exc:
            row["error"] = str(exc)[:200]
        self.cache[key] = row
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with self.cache_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        return row
