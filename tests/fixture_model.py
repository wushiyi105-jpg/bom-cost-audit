"""Deterministic model output for the synthetic HTTP stub."""
from __future__ import annotations

import json
from typing import Any

from bom_cost_audit.domain import spec


def _fmt(value: float) -> str:
    return f"{value:g}"


def _attribution(item: dict[str, Any], facts: dict[str, Any]) -> str:
    numbers = item["numbers"]
    kind = item["kind"]
    amount = item["amount_text"]
    share = item["share_text"]
    if kind == spec.KIND_PRICE:
        return (
            f"{item['name']}报价 {_fmt(numbers['quote_price'])} 元较标准 "
            f"{_fmt(numbers['std_price'])} 元高 {item['anchors'][2]}，单件价差 {amount}、"
            f"占总差异 {share}，属采购端可直接谈的差异。"
        )
    if kind == spec.KIND_QTY:
        return (
            f"{item['name']}实际用量 {_fmt(numbers['qty'])} 高于标准 "
            f"{_fmt(numbers['std_qty'])}，偏差 {item['anchors'][2]}，量差 {amount}、"
            f"占 {share}，要先确认图纸与替代料是否改版。"
        )
    if kind == spec.KIND_SCRAP:
        return (
            f"{item['name']}损耗 {numbers['scrap'] * 100:.1f}% 高于允许 "
            f"{numbers['std_scrap'] * 100:.1f}%，超 {item['anchors'][2]}，损耗差 {amount}、"
            f"占 {share}，指向车削余量与首件报废。"
        )
    if kind == spec.KIND_TIME:
        return (
            f"{item['name']}工序实际 {_fmt(numbers['actual_minutes'])} 分钟超标准 "
            f"{_fmt(numbers['std_minutes'])} 分钟 {item['anchors'][2]}，工时差 {amount}、"
            f"占 {share}，说明节拍与排线偏松。"
        )
    return (
        f"{item['name']}工序费率 {_fmt(numbers['actual_rate'])} 元高于标准 "
        f"{_fmt(numbers['std_rate'])} 元 {item['anchors'][2]}，费率差 {amount}、占 {share}，"
        "需核对工价协议。"
    )


def _action(item: dict[str, Any], facts: dict[str, Any]) -> str:
    numbers = item["numbers"]
    kind = item["kind"]
    supplier = item["supplier"] or "自制工序"
    if kind == spec.KIND_PRICE:
        return (
            f"向{supplier}索取 {item['name']} {_fmt(numbers['quote_price'])} 元的报价单与"
            "调价函，核对生效日期与批量阶梯。"
        )
    if kind == spec.KIND_QTY:
        return (
            f"调取{item['name']}的图纸与替代料清单，核对 {_fmt(numbers['qty'])} 的用量"
            "是否来自新版 BOM。"
        )
    if kind == spec.KIND_SCRAP:
        return (
            f"复盘{supplier}的{item['name']}工艺卡，实测损耗与余量，核对允许 "
            f"{numbers['std_scrap'] * 100:.1f}% 的设定依据。"
        )
    if kind == spec.KIND_TIME:
        return (
            f"调取{item['name']} {_fmt(numbers['actual_minutes'])} 分钟的工时记录与排线表，"
            f"复核标准 {_fmt(numbers['std_minutes'])} 分钟的测定口径。"
        )
    return (
        f"核对{supplier}的工价协议与 {_fmt(numbers['actual_rate'])} 元费率，"
        "确认是否含加班与夜班系数。"
    )


def _note(item: dict[str, Any]) -> str:
    return (
        f"{item['item_id']} 的价格与损耗以采购合同、工艺卡和价格版本为准，"
        "需向采购与工艺双方书面确认。"
    )


PART_TEXT = {
    spec.PART_PRICE: (
        "价差 {amount}集中在丝杆、外壳与导线束三个采购件，占 {share}，"
        "先拿报价单与调价函谈价，再谈批量阶梯。"
    ),
    spec.PART_QTY: (
        "量差 {amount}只来自铜螺母用量超出，占 {share}，先复核图纸与替代料是否改版，"
        "再谈补料。"
    ),
    spec.PART_SCRAP: (
        "损耗差 {amount}由铜螺母与导线束的超损耗构成，占 {share}，"
        "要看车削余量与剥线长度是否稳定。"
    ),
    spec.PART_TIME: (
        "工时差 {amount}来自总装与机加工两道工序，占 {share}，"
        "是仅次于价差的第二大来源，需复核节拍。"
    ),
    spec.PART_RATE: (
        "费率差 {amount}来自两道工序的小时工价上浮，占 {share}，"
        "需核对工价协议与加班口径。"
    ),
}


def _summary(facts: dict[str, Any]) -> str:
    anchors = facts["anchors"]
    counts = facts["counts"]
    price_share = next(
        part["share_text"]
        for part in facts["composition"]
        if part["part_key"] == spec.PART_PRICE
    )
    return (
        f"{anchors['product_id']}（{anchors['bom_version']}）按 {counts['nodes']} 个节点卷积："
        f"标准成本 {anchors['std_cost_text']}、报价成本 {anchors['actual_cost_text']}，"
        f"差异 {anchors['variance_text']}、差异率 {anchors['rate_text']}，"
        f"报价毛利 {anchors['margin_text']} 低于目标 {anchors['target_margin_text']}。"
        f"阻断 {anchors['blocking_text']}集中在丝杆报价、总装工时与铜螺母损耗，"
        "另选外壳价差与机加工工时，共追查 5 项。"
        f"价差占 {price_share} 是主因，工时与费率合计约四成。"
        f"等级 {anchors['level']}：{anchors['verdict']}。"
    )


def select_items(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Blocking items first, then the two largest watch items."""
    blocking = [item for item in facts["items"] if item["blocking"]]
    watch = [item for item in facts["items"] if not item["blocking"]]
    return blocking + watch[:2]


def valid_output(facts: dict[str, Any]) -> dict[str, Any]:
    """Build a gate-clean answer derived only from the program facts."""
    findings = [
        {
            "item_id": item["item_id"],
            "reason_code": item["reason_code"],
            "attribution": _attribution(item, facts),
            "value_text": item["value_text"],
            "action": _action(item, facts),
            "evidence": item["evidence"],
            "note": _note(item),
        }
        for item in select_items(facts)
    ]
    composition = [
        {
            "part_key": part["part_key"],
            "label": part["label"],
            "explanation": PART_TEXT[part["part_key"]].format(
                amount=part["amount_text"],
                share=part["share_text"],
            ),
            "amount_text": part["amount_text"],
        }
        for part in facts["composition"]
    ]
    return {
        "summary": _summary(facts),
        "findings": findings,
        "composition": composition,
        "checks": [
            "核对丝杆与外壳的报价单、调价函与生效日期，确认批量阶梯是否适用。",
            "调取总装与机加工的工时记录，复核标准工时测定与工价协议口径。",
        ],
        "risks": [
            "本单只做成本差异追溯，不构成对外报价、索赔或审计结论。",
            "价差与损耗口径以采购合同、工艺卡与价格版本为准，换版后须重算。",
        ],
    }


def envelope(output: dict[str, Any]) -> str:
    """Wrap an output object in an OpenAI-compatible chat completion body."""
    content = json.dumps(output, ensure_ascii=False)
    return json.dumps(
        {"choices": [{"message": {"role": "assistant", "content": content}}]},
        ensure_ascii=False,
    )
