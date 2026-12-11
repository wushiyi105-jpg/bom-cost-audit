"""Model client tests: configuration, transport errors and output parsing."""
from __future__ import annotations

import json
from typing import Any

import pytest

from bom_cost_audit.domain.model import (
    ModelConfig,
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeout,
    build_messages,
    generate,
    parse_output,
)
from tests.fixture_model import envelope, valid_output


def test_config_requires_all_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "BOM_COST_AUDIT_MODEL_BASE_URL",
        "BOM_COST_AUDIT_MODEL_API_KEY",
        "BOM_COST_AUDIT_MODEL_NAME",
    ):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ModelConfigError):
        ModelConfig.from_env()


def test_config_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOM_COST_AUDIT_MODEL_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("BOM_COST_AUDIT_MODEL_API_KEY", "k")
    monkeypatch.setenv("BOM_COST_AUDIT_MODEL_NAME", "m")
    monkeypatch.setenv("BOM_COST_AUDIT_MODEL_TIMEOUT", "5")
    config = ModelConfig.from_env()
    assert config.base_url.endswith("/v1")
    assert config.timeout == 5.0


def test_generate_roundtrip(model_env: Any, sample_facts: dict[str, Any]) -> None:
    model_env.body = envelope(valid_output(sample_facts))
    output, requests = generate(ModelConfig.from_env(), sample_facts)
    assert requests == 1
    assert output["findings"][0]["item_id"] == "PR-01"
    assert len(model_env.requests) == 1
    payload = model_env.requests[0]
    assert payload["model"] == "synthetic-model"
    assert payload["temperature"] == 0.2


def test_http_error_becomes_model_http_error(
    model_env: Any, sample_facts: dict[str, Any]
) -> None:
    model_env.status = 500
    with pytest.raises(ModelHTTPError):
        generate(ModelConfig.from_env(), sample_facts)


def test_timeout_becomes_model_timeout(model_env: Any, sample_facts: dict[str, Any]) -> None:
    model_env.delay = 1.5
    with pytest.raises(ModelTimeout):
        generate(ModelConfig.from_env(), sample_facts)


def test_unreachable_endpoint(sample_facts: dict[str, Any]) -> None:
    config = ModelConfig(base_url="http://127.0.0.1:9/v1", api_key="k", model="m", timeout=1)
    with pytest.raises(ModelHTTPError):
        generate(config, sample_facts)


def test_non_json_body(model_env: Any, sample_facts: dict[str, Any]) -> None:
    model_env.body = "not json"
    with pytest.raises(ModelOutputError):
        generate(ModelConfig.from_env(), sample_facts)


def test_missing_choices(model_env: Any, sample_facts: dict[str, Any]) -> None:
    model_env.body = json.dumps({"id": "x"})
    with pytest.raises(ModelOutputError):
        generate(ModelConfig.from_env(), sample_facts)


def test_empty_content(model_env: Any, sample_facts: dict[str, Any]) -> None:
    model_env.body = json.dumps({"choices": [{"message": {"content": "   "}}]})
    with pytest.raises(ModelOutputError):
        generate(ModelConfig.from_env(), sample_facts)


def test_fenced_json_is_parsed(sample_facts: dict[str, Any]) -> None:
    body = "```json\n" + json.dumps(valid_output(sample_facts), ensure_ascii=False) + "\n```"
    output = parse_output(body)
    assert output["summary"]


def test_missing_key_is_rejected(sample_facts: dict[str, Any]) -> None:
    payload = valid_output(sample_facts)
    payload.pop("composition")
    with pytest.raises(ModelOutputError) as excinfo:
        parse_output(json.dumps(payload, ensure_ascii=False))
    assert "composition" in str(excinfo.value)


def test_findings_must_be_array(sample_facts: dict[str, Any]) -> None:
    payload = valid_output(sample_facts)
    payload["findings"] = {}
    with pytest.raises(ModelOutputError):
        parse_output(json.dumps(payload, ensure_ascii=False))


def test_summary_must_be_string(sample_facts: dict[str, Any]) -> None:
    payload = valid_output(sample_facts)
    payload["summary"] = 1
    with pytest.raises(ModelOutputError):
        parse_output(json.dumps(payload, ensure_ascii=False))


def test_messages_carry_program_facts(sample_facts: dict[str, Any]) -> None:
    messages = build_messages(sample_facts)
    assert messages[0]["role"] == "system"
    user = messages[1]["content"]
    assert "SYN-ASM-100" in user
    assert "PR-01" in user
    assert "17.9%" in user
    assert "top_blocking" in user
