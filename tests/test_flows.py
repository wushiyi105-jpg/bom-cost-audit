"""End-to-end flows through the CLI, the web app and the engine."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from bom_cost_audit.domain import engine
from bom_cost_audit.domain.engine import GateFailure, TamperError
from bom_cost_audit.domain.model import ModelConfig
from bom_cost_audit.domain.store import SheetStore
from bom_cost_audit.iface.cli import app
from bom_cost_audit.iface.web import app as web_app
from tests.fixture_model import envelope, valid_output

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "bom-cost-audit-case.json"
runner = CliRunner()
client = TestClient(web_app)


@pytest.fixture()
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "flows.sqlite3"
    monkeypatch.setenv("BOM_COST_AUDIT_DB", str(path))
    return path


def _serve(model_env: Any, facts: dict[str, Any], output: dict[str, Any] | None = None) -> Any:
    model_env.body = envelope(output or valid_output(facts))
    return model_env


def _run_cli(*args: str) -> Any:
    return runner.invoke(app, list(args))


def test_cli_run_passes_and_persists(
    db_path: Path, model_env: Any, sample_facts: dict[str, Any]
) -> None:
    _serve(model_env, sample_facts)
    result = _run_cli("run", "--input", str(SAMPLE))
    assert result.exit_code == 0, result.output
    assert "门禁 20 项全部通过" in result.output
    assert "BC-" in result.output
    rows = SheetStore(db_path).list()
    assert len(rows) == 1
    assert rows[0]["status"] == "model_validated"
    assert rows[0]["item_count"] == 8
    assert rows[0]["blocking"] == 3


def test_cli_run_reports_gate_failure(
    db_path: Path, model_env: Any, sample_facts: dict[str, Any]
) -> None:
    output = valid_output(sample_facts)
    output["summary"] = "太短"
    _serve(model_env, sample_facts, output)
    result = _run_cli("run", "--input", str(SAMPLE))
    assert result.exit_code == 4
    assert "门禁未通过" in result.output
    rows = SheetStore(db_path).list()
    assert rows and rows[0]["status"] == "gate_failed"


def test_cli_run_without_model_config(
    db_path: Path, model_env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in (
        "BOM_COST_AUDIT_MODEL_BASE_URL",
        "BOM_COST_AUDIT_MODEL_API_KEY",
        "BOM_COST_AUDIT_MODEL_NAME",
    ):
        monkeypatch.delenv(key, raising=False)
    result = _run_cli("run", "--input", str(SAMPLE))
    assert result.exit_code == 3
    assert "模型未配置" in result.output


def test_cli_history_show_export_confirm(
    tmp_path: Path, db_path: Path, model_env: Any, sample_facts: dict[str, Any]
) -> None:
    _serve(model_env, sample_facts)
    assert _run_cli("run", "--input", str(SAMPLE)).exit_code == 0
    report_id = SheetStore(db_path).list()[0]["report_id"]

    history = _run_cli("history")
    assert report_id in history.output

    show = _run_cli("show", "--report-id", report_id)
    assert show.exit_code == 0
    assert "# BOM差异追溯单" in show.output

    target = tmp_path / "sheet.md"
    export = _run_cli("export", "--report-id", report_id, "--out", str(target))
    assert export.exit_code == 0
    assert target.read_text(encoding="utf-8").startswith("# BOM差异追溯单")

    confirm = _run_cli("confirm", "--report-id", report_id)
    assert confirm.exit_code == 0
    assert "已确认" in confirm.output


def test_cli_intake_writes_draft(tmp_path: Path) -> None:
    out = tmp_path / "draft.json"
    result = _run_cli("intake", "--input", str(SAMPLE), "--out", str(out))
    assert result.exit_code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "model_pending"


def test_cli_rejects_broken_case(tmp_path: Path) -> None:
    case = json.loads(SAMPLE.read_text(encoding="utf-8"))
    case["sources"] = []
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    result = _run_cli("intake", "--input", str(broken), "--out", str(tmp_path / "x.json"))
    assert result.exit_code == 2
    assert "输入无效" in result.output


def test_cli_revise_bumps_version(
    db_path: Path, model_env: Any, sample_facts: dict[str, Any]
) -> None:
    _serve(model_env, sample_facts)
    assert _run_cli("run", "--input", str(SAMPLE)).exit_code == 0
    row = SheetStore(db_path).list()[0]
    patch = json.dumps({"summary": row["payload"]["summary"] + "已复核。"}, ensure_ascii=False)
    result = _run_cli("revise", "--report-id", row["report_id"], "--patch", patch)
    assert result.exit_code == 0, result.output
    assert "v2" in result.output


def test_web_index_sample_healthz() -> None:
    assert client.get("/").status_code == 200
    assert client.get("/sample").status_code == 200
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"


def test_web_create_report_page_and_sheet(
    db_path: Path, model_env: Any, sample_case: dict[str, Any], sample_facts: dict[str, Any]
) -> None:
    _serve(model_env, sample_facts)
    created = client.post("/reports", json=sample_case)
    assert created.status_code == 200, created.text
    payload = created.json()
    assert payload["report_id"].startswith("BC-")
    assert payload["gate"]["passed"] is True
    assert payload["product"]["product_id"] == "SYN-ASM-100"
    assert payload["selected"] == ["PR-01", "TM-01", "SC-01", "PR-02", "TM-02"]
    report_id = payload["report_id"]

    page = client.get(f"/reports/{report_id}/page")
    assert page.status_code == 200
    assert "BOM差异追溯单" in page.text

    sheet = client.get(f"/reports/{report_id}/sheet")
    assert sheet.status_code == 200
    assert sheet.text.startswith("# BOM差异追溯单")

    detail = client.get(f"/reports/{report_id}")
    assert detail.status_code == 200
    assert detail.json()["facts"]["anchors"]["std_cost_text"] == "225.88 元"


def test_web_unknown_report_is_404() -> None:
    assert client.get("/reports/BC-NONE/page").status_code == 404
    assert client.get("/reports/BC-NONE/sheet").status_code == 404
    assert client.post("/reports/BC-NONE/confirm").status_code == 404


def test_web_edits_bump_version(
    db_path: Path, model_env: Any, sample_case: dict[str, Any], sample_facts: dict[str, Any]
) -> None:
    _serve(model_env, sample_facts)
    report_id = client.post("/reports", json=sample_case).json()["report_id"]
    row = SheetStore(db_path).get(report_id)
    patched = row["payload"]["summary"] + "核对说明"
    edited = client.post(f"/reports/{report_id}/edits", json={"summary": patched})
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == 2
    assert edited.json()["gate"]["passed"] is True


def test_web_edits_reject_unknown_key(
    db_path: Path, model_env: Any, sample_case: dict[str, Any], sample_facts: dict[str, Any]
) -> None:
    _serve(model_env, sample_facts)
    report_id = client.post("/reports", json=sample_case).json()["report_id"]
    rejected = client.post(f"/reports/{report_id}/edits", json={"facts": {}})
    assert rejected.status_code == 422


def test_web_confirm_marks_confirmed(
    db_path: Path, model_env: Any, sample_case: dict[str, Any], sample_facts: dict[str, Any]
) -> None:
    _serve(model_env, sample_facts)
    report_id = client.post("/reports", json=sample_case).json()["report_id"]
    confirmed = client.post(f"/reports/{report_id}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    again = client.post(f"/reports/{report_id}/edits", json={"summary": "改稿"})
    assert again.status_code == 409


def test_confirm_detects_tampered_markdown(
    db_path: Path, model_env: Any, sample_case: dict[str, Any], sample_facts: dict[str, Any]
) -> None:
    _serve(model_env, sample_facts)
    record, _ = engine.run_report(
        sample_case, config=ModelConfig.from_env(), store=SheetStore(db_path)
    )
    conn = sqlite3.connect(db_path)
    conn.execute(
        "UPDATE sheets SET markdown = markdown || ? WHERE report_id = ?",
        ("\n篡改", record["report_id"]),
    )
    conn.commit()
    conn.close()
    with pytest.raises(TamperError):
        engine.confirm_report(record["report_id"], store=SheetStore(db_path))


def test_gate_failure_keeps_record(
    db_path: Path, model_env: Any, sample_case: dict[str, Any], sample_facts: dict[str, Any]
) -> None:
    output = valid_output(sample_facts)
    output["findings"][0]["reason_code"] = "WRONG"
    _serve(model_env, sample_facts, output)
    with pytest.raises(GateFailure) as excinfo:
        engine.run_report(sample_case, config=ModelConfig.from_env(), store=SheetStore(db_path))
    assert excinfo.value.record["status"] == "gate_failed"
    stored = SheetStore(db_path).get(excinfo.value.record["report_id"])
    assert stored is not None
    assert stored["status"] == "gate_failed"


def test_synthetic_evidence_is_written(
    tmp_path: Path,
    db_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    model_env: Any,
    sample_case: dict[str, Any],
    sample_facts: dict[str, Any],
) -> None:
    _serve(model_env, sample_facts)
    target = tmp_path / "evidence.json"
    monkeypatch.setenv("BOM_COST_AUDIT_SYNTHETIC_EVIDENCE", str(target))
    record, gate = engine.run_report(
        sample_case, config=ModelConfig.from_env(), store=SheetStore(db_path)
    )
    assert gate["passed"] is True
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["gate_checks"] == 20
    assert payload["item_ids"] == record["facts"]["item_ids"]
    assert payload["selected_ids"] == ["PR-01", "TM-01", "SC-01", "PR-02", "TM-02"]
    assert payload["sheet_bytes"] > 3000
    assert payload["model_run_status"] == "model_validated"
