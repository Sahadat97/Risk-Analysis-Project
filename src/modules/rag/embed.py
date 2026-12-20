"""Embeddings from a local Ollama model, stored next to the cleaned data."""
from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np


class Embedder:
    """`doc_prefix` and `query_prefix` are the task markers the embedding model was trained with."""

    def __init__(self, settings: dict, send=None):
        self.s, self.send = settings, send or self._send

    def _send(self, body: dict) -> dict:
        req = urllib.request.Request(self.s["ollama_url"] + "/api/embed", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)

    def _embed(self, texts: list[str]) -> np.ndarray:
        reply = self.send({"model": self.s["model"], "input": texts, "truncate": True, "keep_alive": "15m"})
        v = np.asarray(reply["embeddings"], dtype=np.float32)
        if len(v) != len(texts):
            raise ValueError("the embedding model returned the wrong number of vectors")
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def query(self, text: str) -> np.ndarray:
        return self._embed([self.s["query_prefix"] + text])[0]

    def documents(self, texts: list[str], folder: Path, part: int = 2000, log=print) -> np.ndarray:
        """Embed in parts. Each part is saved under a hash of its content, so a stopped run resumes and changed text is redone."""
        folder.mkdir(parents=True, exist_ok=True)
        out = []
        for start in range(0, len(texts), part):
            chunk = [self.s["doc_prefix"] + t for t in texts[start:start + part]]
            key = hashlib.sha256("\x00".join([self.s["model"], *chunk]).encode()).hexdigest()[:20]
            path = folder / f"{key}.npy"
            if not path.exists():
                b = self.s["batch"]
                np.save(path, np.vstack([self._embed(chunk[i:i + b]) for i in range(0, len(chunk), b)]))
                log(f"{min(start + part, len(texts))}/{len(texts)} documents embedded", flush=True)
            out.append(np.load(path))
        return np.vstack(out)
