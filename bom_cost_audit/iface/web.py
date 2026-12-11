"""FastAPI entry point for bom_cost_audit."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from bom_cost_audit import __version__
from bom_cost_audit.domain import engine, spec
from bom_cost_audit.domain.engine import (
    CaseValidationError,
    ConfirmedVersionError,
    EditsRejected,
    FactsError,
    GateFailure,
    ReportNotFound,
    TamperError,
)
from bom_cost_audit.domain.model import (
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeout,
)
from bom_cost_audit.domain.store import SheetStore

app = FastAPI(title="BOM 核价", version=__version__)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
SAMPLE = Path(__file__).resolve().parents[2] / "examples" / "bom-cost-audit-case.json"


def _store() -> SheetStore:
    return SheetStore()


def _row_or_404(report_id: str) -> dict[str, Any]:
    row = _store().get(report_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown report: {report_id}")
    return row


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    store = _store()
    rows = store.list()[:8]
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "BOM 核价",
            "difference": spec.DIFFERENCE,
            "model_task": spec.MODEL_TASK,
            "artifact": spec.ARTIFACT_KIND,
            "summary": store.summary(),
            "rows": rows,
            "gate_checks": spec.GATE_CHECKS,
        },
    )


@app.post("/intake")
def intake(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return engine.build_draft(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/reports")
def create_report(case: dict[str, Any]) -> dict[str, Any]:
    try:
        record, gate = engine.run_report(case, store=_store())
    except (CaseValidationError, FactsError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GateFailure as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "gate failed",
                "failed": exc.gate["failed"],
                "report_id": exc.record["report_id"],
            },
        ) from exc
    except (ModelTimeout, ModelHTTPError, ModelOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    facts = record["facts"]
    return {
        "report_id": record["report_id"],
        "version": record["version"],
        "status": record["status"],
        "item_count": record["item_count"],
        "blocking": record["blocking"],
        "gate": {"passed": gate["passed"], "checks": gate["checks_count"]},
        "product": {
            "product_id": facts["cost_object"]["product_id"],
            "name": facts["cost_object"]["product_name"],
            "std_cost_text": facts["anchors"]["std_cost_text"],
            "actual_cost_text": facts["anchors"]["actual_cost_text"],
            "variance_text": facts["anchors"]["variance_text"],
            "rate_text": facts["anchors"]["rate_text"],
        },
        "selected": [item["item_id"] for item in record["payload"]["findings"]],
        "level": facts["level"],
    }


@app.get("/reports")
def list_reports() -> dict[str, Any]:
    store = _store()
    return {
        "summary": store.summary(),
        "reports": [
            {
                "report_id": row["report_id"],
                "case_id": row["case_id"],
                "version": row["version"],
                "status": row["status"],
                "item_count": row["item_count"],
                "blocking": row["blocking"],
                "updated_at": row["updated_at"],
            }
            for row in store.list()
        ],
    }


@app.get("/reports/{report_id}")
def get_report(report_id: str) -> dict[str, Any]:
    row = _row_or_404(report_id)
    return {
        "report_id": row["report_id"],
        "case_id": row["case_id"],
        "version": row["version"],
        "status": row["status"],
        "input_sha256": row["input_sha256"],
        "proof": row["proof"],
        "payload": row["payload"],
        "marks": row["marks"],
        "edits": row["edits"],
        "facts": {
            "totals": row["facts"]["totals"],
            "counts": row["facts"]["counts"],
            "level": row["facts"]["level"],
            "verdict": row["facts"]["verdict"],
            "anchors": row["facts"]["anchors"],
        },
    }


@app.get("/reports/{report_id}/page", response_class=HTMLResponse)
def report_page(request: Request, report_id: str) -> HTMLResponse:
    row = _row_or_404(report_id)
    return templates.TemplateResponse(
        request=request,
        name="card.html",
        context={"row": row, "spec": spec},
    )


@app.get("/reports/{report_id}/sheet", response_class=PlainTextResponse)
def report_sheet(report_id: str) -> PlainTextResponse:
    row = _row_or_404(report_id)
    return PlainTextResponse(row["markdown"], media_type="text/markdown; charset=utf-8")


@app.post("/reports/{report_id}/edits")
def edit_report(report_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    try:
        record = engine.apply_edits(report_id, patch, store=_store())
    except ReportNotFound as exc:
        raise HTTPException(status_code=404, detail=f"unknown report: {report_id}") from exc
    except ConfirmedVersionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except EditsRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "report_id": record["report_id"],
        "version": record["version"],
        "status": record["status"],
        "gate": {"passed": record["marks"]["passed"], "checks": record["marks"]["checks_count"]},
    }


@app.post("/reports/{report_id}/confirm")
def confirm_report(report_id: str) -> dict[str, Any]:
    try:
        record = engine.confirm_report(report_id, store=_store())
    except ReportNotFound as exc:
        raise HTTPException(status_code=404, detail=f"unknown report: {report_id}") from exc
    except TamperError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "report_id": record["report_id"],
        "version": record["version"],
        "status": record["status"],
        "proof": record["proof"],
    }


@app.get("/sample")
def sample() -> dict[str, Any]:
    if not SAMPLE.exists():
        raise HTTPException(status_code=404, detail="sample case missing")
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
