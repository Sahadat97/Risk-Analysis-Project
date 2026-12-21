"""Start the API:  python -m src.api --country <CC> [--port 8000] [--no-documents]

Loads the listings and the document search index once, then serves http://127.0.0.1:<port>/docs."""
import argparse

import uvicorn

from src.tools.load import build_context

from .app import create_app

p = argparse.ArgumentParser()
p.add_argument("--country", required=True)
p.add_argument("--port", type=int, default=8000)
p.add_argument("--no-documents", action="store_true", help="skip loading the document search (ask_documents then loads it on first use)")
a = p.parse_args()
uvicorn.run(create_app(lambda: build_context(a.country, preload_rag=not a.no_documents)), host="127.0.0.1", port=a.port)
