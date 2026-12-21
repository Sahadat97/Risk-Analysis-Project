"""Start the MCP server over stdio:  python -m src.mcp_server --country <CC> [--no-documents]

Run it from the project folder. stdout carries the protocol, so anything printed while loading goes to stderr."""
import argparse
import contextlib
import sys

import anyio
from mcp.server.stdio import stdio_server

from src.tools.load import build_context

from .server import create_server

p = argparse.ArgumentParser()
p.add_argument("--country", required=True)
p.add_argument("--no-documents", action="store_true", help="skip loading the document search (ask_documents loads it on first use)")
a = p.parse_args()


def make_context():
    with contextlib.redirect_stdout(sys.stderr):
        return build_context(a.country, preload_rag=not a.no_documents)


async def main():
    server = create_server(make_context)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())

anyio.run(main)
