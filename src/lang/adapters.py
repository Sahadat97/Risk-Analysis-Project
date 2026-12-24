"""Thin LangChain wrappers. No tool, search or prompt logic lives here: each wrapper passes the call on unchanged."""
from __future__ import annotations

from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_core.tools import StructuredTool, ToolException
from langchain_ollama import ChatOllama

from src.modules.agent.tools import ToolBackend


def _tool(backend: ToolBackend, spec: dict) -> StructuredTool:
    f = spec["function"]
    name = f["name"]

    def call(**args) -> str:
        text, error = backend.call(name, args)
        if error is not None:
            raise ToolException(text)  # becomes a ToolMessage with status "error" and the same text
        return text

    # The schema is passed as JSON schema, so LangChain does not check arguments: src/tools does, with its own messages.
    return StructuredTool(name=name, description=f["description"], args_schema=f["parameters"], func=call, handle_tool_error=True)


def make_tools(backend: ToolBackend) -> list[StructuredTool]:
    """The tools of any backend (direct, api or mcp) as LangChain tools."""
    return [_tool(backend, s) for s in backend.specs()]


class RagRetriever(BaseRetriever):
    """Stage 2 search. `rerank=False` stops after keyword and vector search; True lets the model pick the best few."""
    rag: Any
    rerank: bool = True

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        rows = self.rag.candidates(query, self.rag.embedder.query(query))
        if self.rerank:
            rows = self.rag.rerank(query, rows)
        return [Document(id=self.rag.ids[i], page_content=self.rag.texts[i],
                         metadata={"doc_id": self.rag.ids[i], "kind": str(self.rag.kind[i]), "row": i}) for i in rows]


def chat_model(settings: dict) -> ChatOllama:
    """The agent's model with the options `Agent._chat` sends. `settings`: the `llm` part of config/agent/<CC>.yaml."""
    return ChatOllama(model=settings["model"], base_url=settings["ollama_url"], temperature=0, seed=settings["seed"],
                      num_ctx=settings["num_ctx"], num_predict=400, reasoning=False, keep_alive="15m")
