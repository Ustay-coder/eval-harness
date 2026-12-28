"""Hands the Claude Code CLI's tool calls to one run's Toolbox, as an MCP server on 127.0.0.1."""

from __future__ import annotations

import contextlib
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import TracebackType
from typing import Any

from evalharness.tools import Toolbox


class ToolServer:
    """Serves the tools while the `with` block runs. One agent run needs one server."""

    def __init__(self, tools: Toolbox) -> None:
        self._tools = tools
        # One call at a time. No tool runs once `_failure` or `_closed` is set.
        self._lock = threading.Lock()
        self._failure: Exception | None = None
        self._closed = False
        self._listed = False
        # The port is open to every local program, so the path is a secret.
        path = f"/{secrets.token_urlsafe(32)}"
        self._http = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self, path))
        self._thread = threading.Thread(target=self._http.serve_forever, args=(0.05,), daemon=True)
        self.url = f"http://127.0.0.1:{self._http.server_port}{path}"

    def __enter__(self) -> ToolServer:
        self._thread.start()
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None,
                 traceback: TracebackType | None) -> None:
        with self._lock:
            self._closed = True
        self._http.shutdown()
        self._http.server_close()
        self._thread.join()

    def raise_failure(self) -> None:
        """Raise what a tool call raised, such as StepLimit. The run is over then."""
        if self._failure is not None:
            raise self._failure

    def check_listed(self) -> None:
        """An agent that never saw its tools must not be scored."""
        if not self._listed:
            raise RuntimeError("claude did not load the tools")

    def answer(self, method: str, params: dict[str, Any]) -> dict[str, Any] | None:
        """The result of one MCP request, or None for a method this server does not have."""
        if method == "initialize":
            return {
                "protocolVersion": params["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "evalharness", "version": "1"},
            }
        if method == "tools/list":
            self._listed = True
            return {"tools": [
                {"name": s.name, "description": s.description, "inputSchema": s.input_schema}
                for s in self._tools.specs.values()
            ]}
        if method == "tools/call":
            return self._call(params["name"], params.get("arguments") or {})
        return None

    def _call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if self._failure is not None or self._closed:
                raise ConnectionAbortedError("the run is over")
            try:
                call = self._tools.call(name, args)
            except Exception as exc:
                self._failure = exc
                raise ConnectionAbortedError("the run is over") from exc
        problem = call.blocked or call.error
        text = problem or json.dumps(call.result)
        return {"content": [{"type": "text", "text": text}], "isError": problem is not None}


def _handler(server: ToolServer, path: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def handle(self) -> None:
            # The CLI was killed, or a run that is over drops the call without an answer.
            with contextlib.suppress(ConnectionError):
                super().handle()

        def do_POST(self) -> None:
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path != path:
                return self._send(404)
            if "id" not in request:
                return self._send(202)
            result = server.answer(request["method"], request.get("params") or {})
            reply = {"jsonrpc": "2.0", "id": request["id"]}
            if result is None:
                reply["error"] = {"code": -32601, "message": "method not found"}
            else:
                reply["result"] = result
            return self._send(200, json.dumps(reply).encode())

        def do_GET(self) -> None:
            self._send(405)

        def _send(self, status: int, body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    return Handler
