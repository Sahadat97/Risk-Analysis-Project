"""The agent's API and MCP backends. Both read the tool definitions from the server, hide the `current` argument they
fill themselves, and pass the server's result text to the model."""
from __future__ import annotations

import json

import httpx
from anyio.from_thread import start_blocking_portal

from .tools import ToolBackend


def _hide_current(spec: dict) -> dict:
    spec = json.loads(json.dumps(spec))
    spec["function"]["parameters"]["properties"].pop("current", None)
    return spec


class ApiTools(ToolBackend):
    """Calls the HTTP API (`python -m src.api`). `client`: an httpx.Client, or None to connect to `url`."""
    name = "api"

    def __init__(self, url: str, state: dict, client: httpx.Client | None = None, timeout: float = 600):
        self.http = client or httpx.Client(base_url=url, timeout=timeout)
        self._specs = [_hide_current(s) for s in self._get("/tools")]
        default = self._post("set_dashboard", {})[1]["filters"]  # the server's defaults
        super().__init__(state, default)

    def _get(self, path: str):
        r = self.http.get(path)
        r.raise_for_status()
        return r.json()

    def _post(self, name: str, args: dict) -> tuple[int, dict]:
        r = self.http.post(f"/tools/{name}", json=args)
        return r.status_code, r.json()

    def specs(self) -> list[dict]:
        return self._specs

    def _invoke(self, name, args, current):
        if current is not None:
            args = {**args, "current": current}
        status, body = self._post(name, args)
        if status != 200:
            return body.get("error", f"HTTP {status}"), body.get("error", f"HTTP {status}")
        return json.dumps(body), None

    def close(self) -> None:
        self.http.close()


class McpTools(ToolBackend):
    """Calls the MCP server. `server`: StdioServerParameters to launch it, or a Server object to run it in-process (tests)."""
    name = "mcp"

    def __init__(self, server, state: dict):
        from mcp import Client
        self._portal_cm = start_blocking_portal()
        self.portal = self._portal_cm.__enter__()
        self._client_cm = self.portal.wrap_async_context_manager(Client(server))
        self.client = self._client_cm.__enter__()
        tools = self.portal.call(self.client.list_tools).tools
        self._specs = [_hide_current({"type": "function", "function": {"name": t.name, "description": t.description,
                                                                       "parameters": t.input_schema}}) for t in tools]
        default = json.loads(self._call("set_dashboard", {})[0])["filters"]
        super().__init__(state, default)

    def _call(self, name: str, args: dict) -> tuple[str, bool]:
        r = self.portal.call(self.client.call_tool, name, args)
        return r.content[0].text, r.is_error

    def specs(self) -> list[dict]:
        return self._specs

    def _invoke(self, name, args, current):
        if current is not None:
            args = {**args, "current": current}
        text, is_error = self._call(name, args)
        if is_error:
            error = json.loads(text).get("error", text)
            return error, error
        return text, None

    def close(self) -> None:
        self._client_cm.__exit__(None, None, None)
        self._portal_cm.__exit__(None, None, None)
