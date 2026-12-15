"""Typer command line for bom_cost_audit."""
from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console

from bom_cost_audit import __version__
from bom_cost_audit.domain import agent, ai_settings, engine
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

app = typer.Typer(help="BOM 核价：制造业成本工程")
console = Console()

INPUT_HELP = "案例 JSON 路径"
DB_HELP = "SQLite 路径，默认 build/bom-cost-audit.sqlite3"
REPORT_HELP = "报告编号，例如 BC-XXXX"


@app.command()
def intake(
    input_path: Path = typer.Option(
        ..., "--input", "-i", help=INPUT_HELP, exists=True, dir_okay=False
    ),
    out: Path = typer.Option(..., "--out", "-o", help="草稿输出路径", dir_okay=False),
) -> None:
    """Validate a case and write a model-pending draft."""
    try:
        case = engine.load_case(input_path)
        draft = engine.build_draft(case)
    except (CaseValidationError, json.JSONDecodeError, OSError) as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    console.print(f"[green]已写出草稿：{out}[/green]")
    console.print("状态：model_pending（只有输入校验，尚未调用模型）")


@app.command()
def run(
    input_path: Path = typer.Option(
        ..., "--input", "-i", help=INPUT_HELP, exists=True, dir_okay=False
    ),
    db: Path = typer.Option(None, "--db", help=DB_HELP, dir_okay=False),
) -> None:
    """Roll up the cost tree, call the runtime model and enforce 20 gates."""
    try:
        case = engine.load_case(input_path)
        record, gate = engine.run_report(case, store=SheetStore(db))
    except (CaseValidationError, FactsError, json.JSONDecodeError, OSError) as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    except ModelConfigError as exc:
        console.print(f"[red]模型未配置：{exc}[/red]")
        raise typer.Exit(3) from exc
    except GateFailure as exc:
        console.print(f"[red]门禁未通过：{exc.gate['failed']}[/red]")
        console.print(f"已保留失败版本：{exc.record['report_id']}")
        raise typer.Exit(4) from exc
    except (ModelTimeout, ModelHTTPError, ModelOutputError) as exc:
        console.print(f"[red]模型调用失败：{exc}[/red]")
        raise typer.Exit(5) from exc
    facts = record["facts"]
    totals = facts["totals"]
    anchors = facts["anchors"]
    console.print(f"[green]门禁 {gate['checks_count']} 项全部通过[/green]")
    console.print(f"追溯单完成：{record['report_id']}（v{record['version']}）")
    console.print(
        f"{facts['cost_object']['product_id']} 标准成本 {anchors['std_cost_text']}、"
        f"报价成本 {anchors['actual_cost_text']}、差异 {anchors['variance_text']}"
        f"（{anchors['rate_text']}），追查 {len(record['payload']['findings'])} 项"
        f"（阻断 {record['blocking']}），等级 {facts['level']}"
    )
    console.print(f"报价毛利 {anchors['margin_text']}，目标 {anchors['target_margin_text']}")
    if totals["variance"] < 0:
        console.print("[yellow]差异为负（成本下降），本单仍按绝对值排序[/yellow]")


@app.command()
def show(
    report_id: str = typer.Option(..., "--report-id", "-r", help=REPORT_HELP),
    db: Path = typer.Option(None, "--db", help=DB_HELP, dir_okay=False),
) -> None:
    """Print the rendered markdown of one sheet."""
    row = SheetStore(db).get(report_id)
    if row is None:
        console.print(f"[red]未知报告：{report_id}[/red]")
        raise typer.Exit(2)
    console.print(row["markdown"], markup=False)


@app.command()
def export(
    report_id: str = typer.Option(..., "--report-id", "-r", help=REPORT_HELP),
    out: Path = typer.Option(..., "--out", "-o", help="导出路径", dir_okay=False),
    db: Path = typer.Option(None, "--db", help=DB_HELP, dir_okay=False),
) -> None:
    """Write the rendered markdown to a file."""
    row = SheetStore(db).get(report_id)
    if row is None:
        console.print(f"[red]未知报告：{report_id}[/red]")
        raise typer.Exit(2)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(row["markdown"], encoding="utf-8")
    size = len(row["markdown"].encode("utf-8"))
    console.print(f"[green]已导出：{out}（{size} 字节）[/green]")


@app.command()
def revise(
    report_id: str = typer.Option(..., "--report-id", "-r", help=REPORT_HELP),
    patch: str = typer.Option(..., "--patch", help="JSON 补丁，只允许 output 五个键"),
    db: Path = typer.Option(None, "--db", help=DB_HELP, dir_okay=False),
) -> None:
    """Apply a text patch, re-run the gates and bump the version."""
    try:
        payload = json.loads(patch)
    except json.JSONDecodeError as exc:
        console.print(f"[red]补丁不是合法 JSON：{exc}[/red]")
        raise typer.Exit(2) from exc
    try:
        record = engine.apply_edits(report_id, payload, store=SheetStore(db))
    except ReportNotFound:
        console.print(f"[red]未知报告：{report_id}[/red]")
        raise typer.Exit(2) from None
    except ConfirmedVersionError as exc:
        console.print(f"[red]已确认版本不可修改：{exc}[/red]")
        raise typer.Exit(4) from exc
    except TamperError as exc:
        console.print(f"[red]记录校验失败：{exc}[/red]")
        raise typer.Exit(4) from exc
    except EditsRejected as exc:
        console.print(f"[red]补丁未通过门禁：{exc}[/red]")
        raise typer.Exit(4) from exc
    console.print(f"[green]已升版：{record['report_id']}（v{record['version']}）[/green]")


@app.command()
def confirm(
    report_id: str = typer.Option(..., "--report-id", "-r", help=REPORT_HELP),
    db: Path = typer.Option(None, "--db", help=DB_HELP, dir_okay=False),
) -> None:
    """Verify the proof digest and confirm the sheet."""
    try:
        record = engine.confirm_report(report_id, store=SheetStore(db))
    except ReportNotFound:
        console.print(f"[red]未知报告：{report_id}[/red]")
        raise typer.Exit(2) from None
    except TamperError as exc:
        console.print(f"[red]摘要校验失败：{exc}[/red]")
        raise typer.Exit(4) from exc
    console.print(f"[green]已确认：{record['report_id']}（v{record['version']}）[/green]")


@app.command()
def history(
    limit: int = typer.Option(10, "--limit", "-n", min=1, max=50, help="返回条数"),
    db: Path = typer.Option(None, "--db", help=DB_HELP, dir_okay=False),
) -> None:
    """List recent sheets."""
    rows = SheetStore(db).list()[:limit]
    if not rows:
        console.print("暂无记录")
        return
    for row in rows:
        console.print(
            f"{row['report_id']} v{row['version']} {row['status']} "
            f"候选 {row['item_count']} 阻断 {row['blocking']} {row['updated_at']}"
        )


@app.command()
def doctor() -> None:
    """Report package and sample availability."""
    sample = Path(__file__).resolve().parents[2] / "examples" / "bom-cost-audit-case.json"
    console.print(f"package=bom_cost_audit version={__version__}")
    console.print(f"sample={'ok' if sample.exists() else 'missing'} path={sample}")
    console.print("model env: BOM_COST_AUDIT_MODEL_BASE_URL / _API_KEY / _NAME / _TIMEOUT")
    if not sample.exists():
        raise typer.Exit(1)


if __name__ == "__main__":
    app()

settings_app = typer.Typer(help="BYOK 运行时模型设置")
app.add_typer(settings_app, name="settings")


@app.command()
def agent_run(
    input_path: Path = typer.Option(
        ..., "--input", "-i", help=INPUT_HELP, exists=True, dir_okay=False
    ),
    db: Path = typer.Option(None, "--db", help=DB_HELP, dir_okay=False),
) -> None:
    """Run the tool-or-final agent loop and enforce all gates."""
    try:
        case = engine.load_case(input_path)
        record = agent.run_agent_report(case, store=SheetStore(db))
    except (CaseValidationError, FactsError, json.JSONDecodeError, OSError) as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    except ModelConfigError as exc:
        console.print(f"[red]模型未配置：{exc}[/red]")
        raise typer.Exit(3) from exc
    except GateFailure as exc:
        console.print(f"[red]门禁未通过：{exc.gate['failed']}[/red]")
        raise typer.Exit(4) from exc
    except (ModelTimeout, ModelHTTPError, ModelOutputError) as exc:
        console.print(f"[red]模型调用失败：{exc}[/red]")
        raise typer.Exit(5) from exc
    summary = record["agent_plan"]["summary"]
    console.print(
        f"[green]{record['report_id']} 步数 {summary['step_count']} "
        f"工具 {summary['tools']}[/green]"
    )
    console.print(f"plan_sha256={record['plan_sha256']}")
    console.print(f"final_sha256={record['final_sha256']}")


@app.command()
def agent_confirm(
    report_id: str = typer.Option(..., "--report-id", "-r", help=REPORT_HELP),
    db: Path = typer.Option(None, "--db", help=DB_HELP, dir_okay=False),
) -> None:
    """Replay tool observations and re-run gates before confirming."""
    try:
        record = agent.confirm_agent(report_id, store=SheetStore(db))
    except ReportNotFound:
        console.print(f"[red]未知报告：{report_id}[/red]")
        raise typer.Exit(2) from None
    except TamperError as exc:
        console.print(f"[red]确认失败：{exc}[/red]")
        raise typer.Exit(4) from exc
    console.print(f"[green]已确认：{record['report_id']}[/green]")


@settings_app.command("show")
def settings_show() -> None:
    """Show the effective model settings with a masked key."""
    console.print(json.dumps(ai_settings.settings_view(), ensure_ascii=False, indent=2))


@settings_app.command("save")
def settings_save(
    base_url: str = typer.Option(..., "--base-url", help="模型接口地址"),
    model: str = typer.Option(..., "--model", help="模型名"),
    api_key: str = typer.Option(None, "--api-key", help="API Key，留空表示不修改"),
) -> None:
    """Save BYOK settings in the local encrypted SQLite row."""
    try:
        result = ai_settings.save_settings(base_url, model, api_key)
    except ValueError as exc:
        console.print(f"[red]保存失败：{exc}[/red]")
        raise typer.Exit(2) from exc
    console.print(json.dumps(result, ensure_ascii=False, indent=2))


@settings_app.command("test")
def settings_test() -> None:
    """Send one synthetic probe request using saved settings."""
    try:
        result = ai_settings.probe_saved()
    except ModelConfigError as exc:
        console.print(f"[red]测试失败：{exc}[/red]")
        raise typer.Exit(3) from exc
    console.print(json.dumps(result, ensure_ascii=False, indent=2))


@settings_app.command("clear")
def settings_clear() -> None:
    """Clear the sealed API key while keeping base URL and model."""
    console.print(json.dumps(ai_settings.clear_key(), ensure_ascii=False, indent=2))
