"""Markdown rendering for the BOM variance trace sheet."""
from __future__ import annotations

from typing import Any

from bom_cost_audit.domain import spec


def _fmt(value: float) -> str:
    return f"{value:g}"


def _money(value: float) -> str:
    return f"{value:.2f}"


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(cell.replace("|", "/") for cell in row) + " |")
    return lines


def render_markdown(
    facts: dict[str, Any],
    output: dict[str, Any],
    meta: dict[str, Any],
) -> str:
    cost_object = facts["cost_object"]
    totals = facts["totals"]
    counts = facts["counts"]
    anchors = facts["anchors"]
    findings = [item for item in output.get("findings", []) if isinstance(item, dict)]
    lines: list[str] = []

    lines.append(f"# BOM差异追溯单 · {cost_object['product_name']}")
    lines.append("")
    lines.append(
        f"报告编号 `{meta['report_id']}`　版本 v{meta['version']}　案例 `{meta['case_id']}`　"
        f"模型请求 {meta['model_requests']} 次"
    )
    lines.append("")

    lines.append("## 1. 复核结论")
    lines.append("")
    lines.append(
        f"{cost_object['product_id']}（BOM {cost_object['bom_version']}、"
        f"{cost_object['price_version']}）标准成本 **{anchors['std_cost_text']}**、"
        f"报价成本 **{anchors['actual_cost_text']}**，差异 **{anchors['variance_text']}**，"
        f"差异率 **{anchors['rate_text']}**；按报价 {_fmt(totals['quoted_price'])} 元计，"
        f"毛利 {anchors['margin_text']}，低于目标 {anchors['target_margin_text']}。"
    )
    lines.append("")
    lines.append(
        f"程序共识别 {anchors['blocking_text']}阻断项、{counts['watch']} 条提醒项，"
        f"本轮选出 {len(findings)} 项进入追查计划，等级 **{facts['level']}**："
        f"{facts['verdict']}。"
    )
    lines.append("")
    if facts["level"] == "C":
        lines.append(
            "差异率超过 8% 或阻断项未清零，报价不得直接放行：先把阻断项查到单据层，"
            "再决定调价、换供应商或改工艺。"
        )
        lines.append("")

    lines.append("## 2. 成本对象与口径")
    lines.append("")
    lines.extend(
        _table(
            ["项目", "内容"],
            [
                ["产品编号", cost_object["product_id"]],
                ["产品名称", cost_object["product_name"]],
                ["BOM 版本", cost_object["bom_version"]],
                ["价格版本", cost_object["price_version"]],
                ["币种", cost_object["currency"]],
                ["核算批量", f"{_fmt(cost_object['batch_qty'])} 件"],
                ["对外报价", f"{_fmt(totals['quoted_price'])} 元"],
                ["目标毛利", anchors["target_margin_text"]],
                ["差异率红线", "3% 可控、8% 以上暂停定价（阻断超过 2 条同样暂停）"],
            ],
        )
    )
    lines.append("")
    lines.append(
        "卷积口径：采购件成本 = 用量 × 单价 ×（1 + 损耗）；装配件成本 = 子件成本合计 + "
        "工时 ÷ 60 × 费率。差异按「先价后量再损耗」的顺序分解，父件差异等于子件差异与"
        "自身工时差异之和，全树差异可加。以上全部由程序计算。"
    )
    lines.append("")

    lines.append("## 3. 成本树逐层卷积")
    lines.append("")
    rows = []
    for node in facts["tree"]:
        indent = "　" * node["level"]
        qty_text = f"{_fmt(node['qty'])} / {_fmt(node['std_qty'])}"
        rows.append(
            [
                str(node["level"]),
                indent + node["name"],
                node["part_id"],
                "装配" if node["kind"] == "assembly" else "采购",
                qty_text,
                f"{_money(node['std_cost'])} 元",
                f"{_money(node['actual_cost'])} 元",
                f"{_money(node['variance'])} 元",
            ]
        )
    lines.extend(
        _table(
            ["层级", "节点", "物料号", "类型", "用量/标准", "标准成本", "实际成本", "差异"],
            rows,
        )
    )
    lines.append("")
    lines.append(
        f"全树 {counts['nodes']} 个节点（装配 {counts['assembly']}、采购 {counts['purchased']}），"
        f"汇总标准成本 {anchors['std_cost_text']}、报价成本 {anchors['actual_cost_text']}、"
        f"差异 {anchors['variance_text']}，与根节点一致。"
    )
    lines.append("")
    lines.append("节点明细（工序、供应商与工艺参数）：")
    lines.append("")
    for node in facts["tree"]:
        lines.append(f"- {node['node_id']} {node['name']}：{node['line']}")
    lines.append("")

    lines.append("## 4. 差异构成")
    lines.append("")
    explanation_by_key = {
        part.get("part_key"): part.get("explanation", "")
        for part in output.get("composition", [])
        if isinstance(part, dict)
    }
    rows = []
    for part in facts["composition"]:
        rows.append(
            [
                part["label"],
                part["amount_text"],
                part["share_text"],
                part["formula"],
                str(explanation_by_key.get(part["part_key"], "")),
            ]
        )
    lines.extend(_table(["差异类别", "金额", "占总差异", "口径", "模型解释"], rows))
    lines.append("")
    lines.append(
        f"五类差异合计 {anchors['variance_text']}，与根节点差异一致；"
        "价差与量差看采购与图纸，损耗差看工艺，工时与费率看现场工价。"
    )
    lines.append("")

    lines.append("## 5. 差异清单")
    lines.append("")
    lines.extend(
        _table(
            ["规则", "判定条件", "处理口径"],
            [
                [rule["code"], rule["text"], "阻断" if rule["blocking"] else "提醒"]
                for rule in spec.RULES
            ],
        )
    )
    lines.append("")
    lines.extend(
        _table(
            ["条目", "节点", "物料", "类别", "规则", "严重度", "金额", "占比", "口径值"],
            [
                [
                    item["item_id"],
                    item["node_id"],
                    item["name"],
                    item["label"],
                    item["rule_code"],
                    "阻断" if item["blocking"] else "提醒",
                    item["amount_text"],
                    item["share_text"],
                    item["value_text"],
                ]
                for item in facts["items"]
            ],
        )
    )
    lines.append("")
    lines.append(
        f"候选 {counts['candidates']} 项：价差 {counts['price']}、量差 {counts['qty']}、"
        f"损耗 {counts['scrap']}、工时 {counts['time']}、费率 {counts['rate']}；"
        f"阻断 {counts['blocking']} 条、提醒 {counts['watch']} 条。"
    )
    lines.append("")

    lines.append("## 6. 追查计划")
    lines.append("")
    if not findings:
        lines.append("模型未选出追查项，本单不可用。")
        lines.append("")
    for finding in findings:
        item = next(
            (entry for entry in facts["items"] if entry["item_id"] == finding.get("item_id")),
            None,
        )
        lines.append(f"### {finding.get('item_id')}（{finding.get('reason_code')}）")
        lines.append("")
        if item is not None:
            supplier = item["supplier"] or "自制"
            lines.append(
                f"- 节点：{item['node_id']} {item['name']}（{item['part_id']}），"
                f"工序 {item['process']}，供应商 {supplier}"
            )
        lines.append(f"- 追查依据：{finding.get('attribution', '')}")
        lines.append(f"- 追查动作：{finding.get('action', '')}")
        lines.append(f"- 原文依据：`{finding.get('evidence', '')}`")
        lines.append(f"- 边界说明：{finding.get('note', '')}")
        lines.append(f"- 程序口径值：{finding.get('value_text', '')}")
        lines.append("")

    lines.append("## 7. 风险提示与门禁")
    lines.append("")
    lines.append("发布前核对动作：")
    lines.append("")
    for item in output.get("checks", []):
        lines.append(f"- {item}")
    lines.append("")
    lines.append("核价风险提示：")
    lines.append("")
    for item in output.get("risks", []):
        lines.append(f"- {item}")
    lines.append("")
    gate_checks = {check["id"]: check for check in meta.get("checks", [])}
    lines.extend(
        _table(
            ["门禁", "结果", "检查内容"],
            [
                [
                    check_id,
                    "通过" if gate_checks.get(check_id, {}).get("ok", True) else "未通过",
                    spec.CHECK_LABELS[check_id],
                ]
                for check_id in spec.CHECK_IDS
            ],
        )
    )
    lines.append("")
    lines.append(
        f"门禁 {meta['gate_checks']} 项，通过 {meta['gate_checks'] - len(meta['gate_failed'])} 项；"
        f"模型请求 {meta['model_requests']} 次。"
    )
    lines.append("")

    lines.append("## 8. 来源与摘要")
    lines.append("")
    lines.append(f"- 输入摘要：`{meta['input_sha256']}`")
    sample_kind = "合成" if facts["synthetic"] else "真实"
    lines.append(f"- 案例：`{meta['case_id']}`　批次样例：{sample_kind}")
    lines.append(f"- 成本口径日期：{facts['as_of']}")
    for source in meta["sources"]:
        lines.append(f"- 来源：{source['name']}（{source['version']}）")
    lines.append(
        f"- 程序摘要：标准成本 {anchors['std_cost_text']}、报价成本 {anchors['actual_cost_text']}、"
        f"差异 {anchors['variance_text']}（{anchors['rate_text']}）、"
        f"阻断 {counts['blocking']} 条、等级 {facts['level']}。"
    )
    lines.append("")
    lines.append(
        "本追溯单由程序卷积与运行时模型取舍共同生成；单价、用量、损耗、工时、费率、"
        "差异金额与等级均由程序确定，模型只选追查项、写依据与动作。产物用于核价前的"
        "差异追溯，不构成对外报价或索赔结论。"
    )
    lines.append("")
    return "\n".join(lines)
