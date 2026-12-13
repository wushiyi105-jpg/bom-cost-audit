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
        self.delay = 0.0
        self.queue: list[str] = []
        self.requests: list[dict[str, Any]] = []
        self.base_url = ""


@pytest.fixture()
def model_state() -> Iterator[ModelState]:
    state = ModelState()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            state.requests.append(json.loads(raw))
            if state.delay:
                time.sleep(state.delay)
            if state.queue:
                content = state.queue.pop(0)
                payload = json.dumps(
                    {"choices": [{"message": {"content": content}}]}, ensure_ascii=False
                ).encode("utf-8")
            else:
                payload = state.body.encode("utf-8")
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
def model_env(monkeypatch: pytest.MonkeyPatch, model_state: ModelState) -> ModelState:
    monkeypatch.setenv("BOM_COST_AUDIT_MODEL_BASE_URL", model_state.base_url)
    monkeypatch.setenv("BOM_COST_AUDIT_MODEL_API_KEY", "synthetic-key")
    monkeypatch.setenv("BOM_COST_AUDIT_MODEL_NAME", "synthetic-model")
    monkeypatch.setenv("BOM_COST_AUDIT_MODEL_TIMEOUT", "1")
    return model_state
