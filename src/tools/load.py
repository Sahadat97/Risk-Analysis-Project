"""Builds a ToolContext from a country's outputs, for the API and the MCP server."""
from __future__ import annotations

from functools import lru_cache

from src.deliverables.data import listings, load
from src.pipeline.config import load_config

from .core import ToolContext


def build_context(country: str, root=None, preload_rag: bool = False) -> ToolContext:
    """`preload_rag`: load the 63,000-document search index now (a server should), not on the first question."""
    cfg = load_config(country, root=root)
    o = load(cfg.country, root=cfg.root)

    @lru_cache(maxsize=1)
    def rag():
        from src.modules.rag.run import load_rag
        return load_rag(cfg)[0]

    if preload_rag:
        rag()
    return ToolContext(o, listings(o), rag)
