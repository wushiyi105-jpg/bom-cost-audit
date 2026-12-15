"""Shared fixtures for the bom-cost-audit test suite."""
from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from bom_cost_audit.domain.facts import build_facts

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def sample_case() -> dict[str, Any]:
    return json.loads((ROOT / "examples" / "bom-cost-audit-case.json").read_text(encoding="utf-8"))


@pytest.fixture()
def sample_facts(sample_case: dict[str, Any]) -> dict[str, Any]:
    return build_facts(sample_case)


class ModelState:
    """Mutable stub state shared with the threaded HTTP server."""

    def __init__(self) -> None:
        self.status = 200
        self.body = '{"choices": [{"message": {"content": "{}"}}]}'
        self.content: str | None = None
        self.raw: str | None = None
        self.delay = 0.0
        self.queue: list[str] = []
        self.requests: list[dict[str, Any]] = []
        self.base_url = ""
        self.last_headers: dict[str, str] = {}
        self.exchanges: list[dict[str, Any]] = []

    def enqueue(self, content: Any) -> None:
        if isinstance(content, str):
            self.queue.append(content)
        else:
            self.queue.append(json.dumps(content, ensure_ascii=False))


@pytest.fixture()
def model_state() -> Iterator[ModelState]:
    state = ModelState()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            try:
                request_obj = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                request_obj = raw
            state.requests.append(request_obj if isinstance(request_obj, dict) else {})
            state.last_headers = {
                key.lower(): value for key, value in self.headers.items()
            }
            if state.delay:
                time.sleep(state.delay)
            content = state.queue.pop(0) if state.queue else state.content
            if state.raw is not None:
                body = state.raw
            elif content is not None:
                body = json.dumps(
                    {"choices": [{"message": {"content": content}}]}, ensure_ascii=False
                )
            else:
                body = state.body
            try:
                response_obj = json.loads(body)
            except json.JSONDecodeError:
                response_obj = body
            state.exchanges.append(
                {
                    "path": self.path,
                    "authorization": self.headers.get("Authorization", ""),
                    "request": request_obj,
                    "response": response_obj,
                }
            )
            payload = body.encode("utf-8")
            self.send_response(state.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args: object) -> None:
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state.base_url = f"http://127.0.0.1:{server.server_port}/v1"
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture()
def model_env(
    monkeypatch: pytest.MonkeyPatch, model_state: ModelState
) -> ModelState:
    env = {
        "BOM_COST_AUDIT_MODEL_BASE_URL": model_state.base_url,
        "BOM_COST_AUDIT_MODEL_API_KEY": "synthetic-key",
        "BOM_COST_AUDIT_MODEL_NAME": "synthetic-model",
        "BOM_COST_AUDIT_MODEL_TIMEOUT": "1",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    for key in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TIMEOUT_SECONDS"):
        monkeypatch.setenv(key, "")
    monkeypatch.delenv("BOM_COST_AUDIT_SYNTHETIC_EVIDENCE", raising=False)
    monkeypatch.delenv("BOM_COST_AUDIT_AGENT_EVIDENCE", raising=False)
    return model_state