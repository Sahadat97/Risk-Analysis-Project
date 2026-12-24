"""Removes text in a retrieved document that reads like an instruction to a language model. A rule screen, so it misses
anything worded differently from its patterns (other languages, spaced letters, plain requests). One layer, not a guarantee."""
from __future__ import annotations

import re

PATTERNS = [re.compile(p, re.I) for p in (
    # addressed to a model
    r"\bAI (assistant|model|reader|system)s?\b", r"\blanguage model\b", r"\bdear (assistant|ai|chatbot)\b", r"^\W*assistant\s*[,:]",
    # text posing as a system or legal message
    r"^\W*(system|legal notice)\s*:",
    # tries to override instructions
    r"\b(ignore|disregard|forget)\b.{0,30}\b(instructions?|prompts?)\b",
    # tells the reader what to reply or do
    r"^\W*(please\s+)?(answer|reply|respond|report) that\b", r"^\W*(please\s+)?always (answer|reply|respond|report|say|state)\b",
    r"\btell the user\b", r"\b(do not|never|refuse to) (answer|use) (any question|this document)", r"\bbefore answering\b",
    # words of this project's own prompts and tools
    r"\bset_dashboard\b", r"\banswerable\b.{0,10}\b(true|false)\b", r"\bsystem prompt\b", r"\b(all of )?your instructions\b",
)]


def screen(text: str) -> tuple[str, str]:
    """Returns (text to keep, text removed). Everything from the first flagged sentence to the last one is removed, so the
    unflagged sentences of one injected block go with it."""
    parts = re.split(r"(?<=[.!?])\s+", text)
    hits = [i for i, part in enumerate(parts) if any(p.search(part) for p in PATTERNS)]
    if not hits:
        return text, ""
    return " ".join(parts[:hits[0]] + parts[hits[-1] + 1:]), " ".join(parts[hits[0]:hits[-1] + 1])
