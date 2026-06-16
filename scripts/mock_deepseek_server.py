#!/usr/bin/env python3
"""Small DeepSeek-compatible mock server for local OpenCode wiring tests.

It implements the subset needed by OpenCode's OpenAI-compatible provider:

* GET /v1/models
* POST /v1/chat/completions

Set MOCK_DEEPSEEK_RESPONSE to control the assistant content. Streaming requests
receive server-sent events; non-streaming requests receive one JSON response.
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import time


DEFAULT_RESPONSE = json.dumps({"mock": True, "status": "ok"}, separators=(",", ":"))


def _response_text() -> str:
    return os.environ.get("MOCK_DEEPSEEK_RESPONSE", DEFAULT_RESPONSE)


class Handler(BaseHTTPRequestHandler):
    server_version = "MockDeepSeek/0.1"

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") == "/v1/models":
            body = {
                "object": "list",
                "data": [
                    {"id": "mock-deepseek", "object": "model", "owned_by": "mock"},
                    {"id": "deepseek-v4-pro", "object": "model", "owned_by": "deepseek"},
                    {"id": "deepseek-v4-flash", "object": "model", "owned_by": "deepseek"},
                ],
            }
            self._json(200, body)
            return
        self._json(404, {"error": {"message": f"unknown path: {self.path}"}})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.rstrip("/") not in {"/v1/chat/completions", "/chat/completions"}:
            self._json(404, {"error": {"message": f"unknown path: {self.path}"}})
            return
        length = int(self.headers.get("content-length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            request = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._json(400, {"error": {"message": "request body must be JSON"}})
            return
        content = _response_text()
        if request.get("stream"):
            self._stream(content)
        else:
            self._json(
                200,
                {
                    "id": "chatcmpl-mock",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": request.get("model", "mock-deepseek"),
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": content},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                },
            )

    def log_message(self, fmt: str, *args) -> None:
        if os.environ.get("MOCK_DEEPSEEK_QUIET") == "1":
            return
        super().log_message(fmt, *args)

    def _json(self, status: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _stream(self, content: str) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.end_headers()
        chunk = {
            "id": "chatcmpl-mock",
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": "mock-deepseek",
            "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": None}],
        }
        done = {
            "id": "chatcmpl-mock",
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": "mock-deepseek",
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
        for payload in (chunk, done):
            self.wfile.write(f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"mock DeepSeek server listening on http://{args.host}:{args.port}/v1", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
