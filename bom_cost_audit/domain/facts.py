"""Deterministic multi-level BOM roll-up and variance attribution."""
from __future__ import annotations

import re
from typing import Any

from bom_cost_audit.domain import spec

KIND_PURCHASED = "purchased"
KIND_ASSEMBLY = "assembly"


class FactsError(ValueError):
    """Raised when the BOM facts cannot be turned into a cost tree."""


def _num(value: Any, field: str, *, minimum: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FactsError(f"{field} must be a number")
    number = float(value)
    if number < minimum:
        raise FactsError(f"{field} must be >= {minimum}")
    return number


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FactsError(f"{field} must be a non-empty string")
    return value.strip()


def _obj(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise FactsError(f"{field} must be an object")
    return value


def _pick(source: dict[str, Any], key: str, field: str) -> Any:
    if key not in source:
        raise FactsError(f"missing field: {field}.{key}")
    return source[key]


def _fmt(value: float) -> str:
    return f"{value:g}"


def _money(value: float) -> str:
    return f"{value:.2f}"


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _node(raw: Any, index: int) -> dict[str, Any]:
    node = _obj(raw, f"nodes[{index}]")
    node_id = _text(_pick(node, "node_id", "node"), "node_id")
    kind = _text(_pick(node, "kind", "node"), "kind")
    if kind not in (KIND_PURCHASED, KIND_ASSEMBLY):
        raise FactsError(f"{node_id} kind must be one of {[KIND_PURCHASED, KIND_ASSEMBLY]}")
    parent = node.get("parent_id")
    if parent is not None:
        parent = _text(parent, f"{node_id}.parent_id")
    level = node.get("level", 0)
    if isinstance(level, bool) or not isinstance(level, int) or level < 0:
        raise FactsError(f"{node_id} level must be a non-negative integer")
    std_qty = _num(_pick(node, "std_qty", "node"), f"{node_id}.std_qty", minimum=0.0001)
    qty = _num(_pick(node, "qty", "node"), f"{node_id}.qty", minimum=0.0001)
    entry: dict[str, Any] = {
        "node_id": node_id,
        "part_id": _text(_pick(node, "part_id", "node"), f"{node_id}.part_id"),
        "name": _text(_pick(node, "name", "node"), f"{node_id}.name"),
        "level": level,
        "parent_id": parent,
        "kind": kind,
        "process": _text(_pick(node, "process", "node"), f"{node_id}.process"),
        "supplier": node.get("supplier"),
        "std_qty": std_qty,
        "qty": qty,
    }
    if entry["supplier"] is not None:
        entry["supplier"] = _text(entry["supplier"], f"{node_id}.supplier")
    if kind == KIND_PURCHASED:
        entry["std_price"] = _num(
            _pick(node, "std_price", "node"), f"{node_id}.std_price", minimum=0.0001
        )
        entry["quote_price"] = _num(
            _pick(node, "quote_price", "node"), f"{node_id}.quote_price", minimum=0.0001
        )
        entry["std_scrap"] = _num(
            node.get("std_scrap", 0.0), f"{node_id}.std_scrap"
        )
        entry["scrap"] = _num(node.get("scrap", 0.0), f"{node_id}.scrap")
        if entry["std_scrap"] > 0.9 or entry["scrap"] > 0.9:
            raise FactsError(f"{node_id} scrap rate must be below 0.9")
    else:
        entry["std_minutes"] = _num(
            _pick(node, "std_minutes", "node"), f"{node_id}.std_minutes", minimum=0.0001
        )
        entry["actual_minutes"] = _num(
            _pick(node, "actual_minutes", "node"), f"{node_id}.actual_minutes", minimum=0.0001
        )
        entry["std_rate"] = _num(
            _pick(node, "std_rate", "node"), f"{node_id}.std_rate", minimum=0.0001
        )
        entry["actual_rate"] = _num(
            _pick(node, "actual_rate", "node"), f"{node_id}.actual_rate", minimum=0.0001
        )
    return entry


def _nodes(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) < 3:
        raise FactsError("facts.nodes must list at least three nodes")
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        node = _node(item, index)
        if node["node_id"] in seen:
            raise FactsError(f"duplicate node_id: {node['node_id']}")
        seen.add(node["node_id"])
        nodes.append(node)
    return nodes


def _roll(
    node_id: str,
    by_id: dict[str, dict[str, Any]],
    children: dict[str, list[str]],
    rolled: dict[str, dict[str, Any]],
    stack: tuple[str, ...] = (),
) -> dict[str, Any]:
    if node_id in rolled:
        return rolled[node_id]
    if node_id in stack:
        raise FactsError(f"BOM cycle detected at {node_id}")
    node = by_id[node_id]
    if node["kind"] == KIND_PURCHASED:
        std_cost = node["std_qty"] * node["std_price"] * (1 + node["std_scrap"])
        after_price = node["std_qty"] * node["quote_price"] * (1 + node["std_scrap"])
        after_qty = node["qty"] * node["quote_price"] * (1 + node["std_scrap"])
        actual_cost = node["qty"] * node["quote_price"] * (1 + node["scrap"])
        parts = {
            spec.KIND_PRICE: after_price - std_cost,
            spec.KIND_QTY: after_qty - after_price,
            spec.KIND_SCRAP: actual_cost - after_qty,
            spec.KIND_TIME: 0.0,
            spec.KIND_RATE: 0.0,
        }
    else:
        if not children[node_id]:
            raise FactsError(f"assembly {node_id} must own at least one child node")
        kids = [
            _roll(child, by_id, children, rolled, (*stack, node_id))
            for child in children[node_id]
        ]
        std_cost = (
            sum(kid["std_cost"] for kid in kids)
            + node["std_minutes"] / 60 * node["std_rate"]
        )
        actual_cost = (
            sum(kid["actual_cost"] for kid in kids)
            + node["actual_minutes"] / 60 * node["actual_rate"]
        )
        time_var = (node["actual_minutes"] - node["std_minutes"]) / 60 * node["std_rate"]
        rate_var = node["actual_minutes"] / 60 * (node["actual_rate"] - node["std_rate"])
        parts = {
            spec.KIND_PRICE: 0.0,
            spec.KIND_QTY: 0.0,
            spec.KIND_SCRAP: 0.0,
            spec.KIND_TIME: time_var,
            spec.KIND_RATE: rate_var,
        }
    entry = dict(node)
    entry["std_cost"] = std_cost
    entry["actual_cost"] = actual_cost
    entry["variance"] = actual_cost - std_cost
    entry["parts"] = parts
    entry["own_variance"] = sum(parts.values())
    entry["children"] = list(children[node_id])
    if abs(entry["own_variance"] - (actual_cost - std_cost)) > 0.01 and not children[node_id]:
        raise FactsError(f"{node_id} variance does not add up")
    rolled[node_id] = entry
    return entry


def _flag(kind: str, ratio: float) -> str | None:
    block, watch = spec.FLAG_RULES[kind]
    if ratio >= block - 1e-9:
        return "block"
    if ratio >= watch - 1e-9:
        return "watch"
    return None


def _node_flags(node: dict[str, Any]) -> dict[str, dict[str, Any]]:
    flags: dict[str, dict[str, Any]] = {}
    if node["kind"] == KIND_PURCHASED:
        rates = {
            spec.KIND_PRICE: (node["quote_price"] - node["std_price"]) / node["std_price"],
            spec.KIND_QTY: (node["qty"] - node["std_qty"]) / node["std_qty"],
            spec.KIND_SCRAP: node["scrap"] - node["std_scrap"],
        }
    else:
        rates = {
            spec.KIND_TIME: (node["actual_minutes"] - node["std_minutes"])
            / node["std_minutes"],
            spec.KIND_RATE: (node["actual_rate"] - node["std_rate"]) / node["std_rate"],
        }
    for kind, ratio in rates.items():
        level = _flag(kind, ratio)
        if level is not None:
            flags[kind] = {"level": level, "ratio": ratio}
    return flags


def _value_text(node: dict[str, Any], kind: str, amount_text: str) -> str:
    if kind == spec.KIND_PRICE:
        gap = _pct(node["quote_price"] / node["std_price"] - 1)
        return (
            f"价差 {amount_text} 元，报价 {_fmt(node['quote_price'])} 元 / "
            f"标准 {_fmt(node['std_price'])} 元（{gap}）"
        )
    if kind == spec.KIND_QTY:
        return (
            f"量差 {amount_text} 元，用量 {_fmt(node['qty'])} / 标准 "
            f"{_fmt(node['std_qty'])}（{_pct(node['qty'] / node['std_qty'] - 1)}）"
        )
    if kind == spec.KIND_SCRAP:
        delta = node["scrap"] - node["std_scrap"]
        return (
            f"损耗差 {amount_text} 元，损耗 {_pct(node['scrap'])} / 允许 "
            f"{_pct(node['std_scrap'])}（{delta * 100:.1f} 个百分点）"
        )
    if kind == spec.KIND_TIME:
        return (
            f"工时差 {amount_text} 元，工时 {_fmt(node['actual_minutes'])} 分钟 / 标准 "
            f"{_fmt(node['std_minutes'])} 分钟"
            f"（{_pct(node['actual_minutes'] / node['std_minutes'] - 1)}）"
        )
    return (
        f"费率差 {amount_text} 元，费率 {_fmt(node['actual_rate'])} 元/小时 / 标准 "
        f"{_fmt(node['std_rate'])} 元/小时"
        f"（{_pct(node['actual_rate'] / node['std_rate'] - 1)}）"
    )


def _metric_anchor(node: dict[str, Any], kind: str) -> str:
    if kind == spec.KIND_PRICE:
        return _pct(node["quote_price"] / node["std_price"] - 1)
    if kind == spec.KIND_QTY:
        return _pct(node["qty"] / node["std_qty"] - 1)
    if kind == spec.KIND_SCRAP:
        return f"{(node['scrap'] - node['std_scrap']) * 100:.1f} 个百分点"
    if kind == spec.KIND_TIME:
        return _pct(node["actual_minutes"] / node["std_minutes"] - 1)
    return _pct(node["actual_rate"] / node["std_rate"] - 1)


def _line(node: dict[str, Any]) -> str:
    if node["kind"] == KIND_PURCHASED:
        supplier = node.get("supplier") or "未登记供应商"
        return (
            f"{node['node_id']} {node['part_id']} {node['name']} 采购 {supplier} "
            f"用量 {_fmt(node['qty'])}/{_fmt(node['std_qty'])} "
            f"单价 {_fmt(node['quote_price'])} 元 标准 {_fmt(node['std_price'])} 元 "
            f"损耗 {_pct(node['scrap'])}/{_pct(node['std_scrap'])}"
        )
    return (
        f"{node['node_id']} {node['part_id']} {node['name']} 工序 {node['process']} "
        f"工时 {_fmt(node['actual_minutes'])} 分钟 标准 {_fmt(node['std_minutes'])} 分钟 "
        f"费率 {_fmt(node['actual_rate'])} 元 标准 {_fmt(node['std_rate'])} 元"
    )


def build_facts(case: dict[str, Any]) -> dict[str, Any]:
    facts = _obj(_pick(case, "facts", "facts"), "facts")
    cost_object = _obj(_pick(facts, "cost_object", "facts"), "cost_object")
    policy = _obj(facts.get("policy", {}), "policy")
    as_of = _text(facts.get("as_of", ""), "facts.as_of")
    synthetic = bool(facts.get("synthetic", False))

    product_id = _text(_pick(cost_object, "product_id", "cost_object"), "product_id")
    product_name = _text(_pick(cost_object, "product_name", "cost_object"), "product_name")
    bom_version = _text(_pick(cost_object, "bom_version", "cost_object"), "bom_version")
    price_version = _text(_pick(cost_object, "price_version", "cost_object"), "price_version")
    currency = _text(cost_object.get("currency", "CNY"), "currency")
    batch_qty = _num(cost_object.get("batch_qty", 1), "batch_qty", minimum=1)
    quoted_price = _num(
        _pick(cost_object, "quoted_price", "cost_object"), "quoted_price", minimum=0.0001
    )
    target_margin = _num(policy.get("target_margin", 0.18), "target_margin")

    raw_nodes = _pick(facts, "nodes", "facts")
    if isinstance(raw_nodes, list):
        raw_roots = [
            item
            for item in raw_nodes
            if isinstance(item, dict) and item.get("parent_id") is None
        ]
        if len(raw_roots) == 1 and raw_roots[0].get("kind") != KIND_ASSEMBLY:
            raise FactsError("root node must be an assembly")
    nodes = _nodes(raw_nodes)
    by_id = {node["node_id"]: node for node in nodes}
    children: dict[str, list[str]] = {node["node_id"]: [] for node in nodes}
    roots: list[dict[str, Any]] = []
    for node in nodes:
        parent = node["parent_id"]
        if parent is None:
            roots.append(node)
            continue
        if parent not in by_id:
            raise FactsError(f"unknown parent_id on {node['node_id']}: {parent}")
        if by_id[parent]["kind"] == KIND_PURCHASED:
            raise FactsError(
                f"BOM cycle detected: purchased node {parent} owns child {node['node_id']}"
            )
        children[parent].append(node["node_id"])
    if len(roots) != 1:
        raise FactsError("facts.nodes must contain exactly one root node")
    root_id = roots[0]["node_id"]
    if roots[0]["kind"] != KIND_ASSEMBLY:
        raise FactsError("root node must be an assembly")

    rolled: dict[str, dict[str, Any]] = {}
    for node in nodes:
        _roll(node["node_id"], by_id, children, rolled)
    tree = [rolled[node["node_id"]] for node in nodes]
    tree.sort(key=lambda entry: (entry["level"], entry["node_id"]))

    root = rolled[root_id]
    std_cost = root["std_cost"]
    actual_cost = root["actual_cost"]
    variance = actual_cost - std_cost
    if std_cost <= 0:
        raise FactsError("standard cost must be positive")
    variance_rate = variance / std_cost
    quoted_margin = (quoted_price - actual_cost) / quoted_price

    totals_parts = {kind: 0.0 for kind in spec.ITEM_KINDS}
    for node in tree:
        for kind, amount in node["parts"].items():
            totals_parts[kind] += amount

    trace_parts = [
        f"{product_id} {product_name} BOM {bom_version} 价格版本 {price_version} "
        f"{currency} 批量 {_fmt(batch_qty)} 报价 {_fmt(quoted_price)} 元",
        f"标准成本 {_money(std_cost)} 元 报价成本 {_money(actual_cost)} 元 "
        f"差异 {_money(variance)} 元 差异率 {_pct(variance_rate)} "
        f"报价毛利 {_pct(quoted_margin)} 目标毛利 {_pct(target_margin)}",
    ]
    for node in tree:
        trace_parts.append(_line(node))
        trace_parts.append(
            f"{node['node_id']} 标准 {_money(node['std_cost'])} 元 "
            f"实际 {_money(node['actual_cost'])} 元 差异 {_money(node['variance'])} 元"
        )
    for rule in spec.RULES:
        trace_parts.append(f"{rule['code']} {rule['text']}")
    trace_text = "\n".join(trace_parts)

    absorbing = abs(variance) if variance else 1.0
    items: list[dict[str, Any]] = []
    for node in tree:
        flags = _node_flags(node)
        if not flags and abs(node["own_variance"]) < spec.CANDIDATE_MIN_VARIANCE:
            continue
        blocking_flags = [
            kind for kind in spec.ITEM_KINDS if flags.get(kind, {}).get("level") == "block"
        ]
        pool = blocking_flags or [kind for kind in spec.ITEM_KINDS if kind in flags]
        if not pool:
            pool = [kind for kind in spec.ITEM_KINDS if node["parts"][kind]]
        priority = spec.ITEM_KINDS.index
        primary = max(pool, key=lambda kind: (abs(node["parts"][kind]), -priority(kind)))
        amount = node["parts"][primary]
        amount_text = _money(amount)
        share = amount / absorbing
        value_text = _value_text(node, primary, amount_text)
        if not spec.LIMITS["value_text"][0] <= len(value_text) <= spec.LIMITS["value_text"][1]:
            raise FactsError(
                f"{node['node_id']} value_text length {len(value_text)} out of limits"
            )
        items.append(
            {
                "kind": primary,
                "label": spec.KIND_LABELS[primary],
                "reason_code": spec.REASON_CODES[primary],
                "reason_label": spec.REASON_LABELS[spec.REASON_CODES[primary]],
                "rule_code": spec.RULE_BY_KIND[primary],
                "node_id": node["node_id"],
                "part_id": node["part_id"],
                "name": node["name"],
                "level": node["level"],
                "process": node["process"],
                "supplier": node.get("supplier"),
                "blocking": bool(blocking_flags),
                "flags": [kind for kind in spec.ITEM_KINDS if kind in flags],
                "value_text": value_text,
                "amount": amount,
                "amount_text": f"{amount_text} 元",
                "share": share,
                "share_text": _pct(share),
                "anchors": [f"{amount_text} 元", _pct(share), _metric_anchor(node, primary)],
                "numbers": {
                    "amount": amount,
                    "share": share,
                    "variance": node["own_variance"],
                    "quote_price": node.get("quote_price"),
                    "std_price": node.get("std_price"),
                    "qty": node.get("qty"),
                    "std_qty": node.get("std_qty"),
                    "scrap": node.get("scrap"),
                    "std_scrap": node.get("std_scrap"),
                    "actual_minutes": node.get("actual_minutes"),
                    "std_minutes": node.get("std_minutes"),
                    "actual_rate": node.get("actual_rate"),
                    "std_rate": node.get("std_rate"),
                },
                "evidence": _line(node),
                "basis": f"{node['node_id']}.parts[{primary}]",
            }
        )
    items.sort(
        key=lambda item: (0 if item["blocking"] else 1, -abs(item["amount"]), item["node_id"])
    )
    counters = {kind: 0 for kind in spec.ITEM_KINDS}
    for item in items:
        counters[item["kind"]] += 1
        item["item_id"] = f"{spec.KIND_PREFIX[item['kind']]}-{counters[item['kind']]:02d}"

    blocking = sum(1 for item in items if item["blocking"])
    parts = []
    for part_key in spec.PART_ORDER:
        kind = spec.KIND_OF_PART[part_key]
        amount = totals_parts[kind]
        parts.append(
            {
                "part_key": part_key,
                "label": spec.PART_LABELS[part_key],
                "amount": amount,
                "amount_text": f"{_money(amount)} 元",
                "share": amount / absorbing,
                "share_text": _pct(amount / absorbing),
                "formula": spec.REASON_LABELS[spec.REASON_CODES[kind]],
            }
        )
    part_sum = sum(part["amount"] for part in parts)
    if abs(part_sum - variance) > 0.01:
        raise FactsError(f"variance parts do not add up: variance={variance} parts={part_sum}")

    if (
        variance_rate <= spec.LEVEL_A_RATE
        and blocking == 0
        and quoted_margin >= target_margin
    ):
        level = "A"
    elif (
        variance_rate <= spec.LEVEL_B_RATE
        and blocking <= spec.LEVEL_B_BLOCKING
        and quoted_margin >= target_margin - 0.05
    ):
        level = "B"
    else:
        level = "C"
    verdict = spec.LEVELS[level]

    counts = {
        "nodes": len(tree),
        "purchased": sum(1 for node in tree if node["kind"] == KIND_PURCHASED),
        "assembly": sum(1 for node in tree if node["kind"] == KIND_ASSEMBLY),
        "candidates": len(items),
        "items": len(items),
        "blocking": blocking,
        "watch": len(items) - blocking,
        "price": sum(1 for item in items if item["kind"] == spec.KIND_PRICE),
        "qty": sum(1 for item in items if item["kind"] == spec.KIND_QTY),
        "scrap": sum(1 for item in items if item["kind"] == spec.KIND_SCRAP),
        "time": sum(1 for item in items if item["kind"] == spec.KIND_TIME),
        "rate": sum(1 for item in items if item["kind"] == spec.KIND_RATE),
        "parts": len(parts),
        "rules": len(spec.RULES),
    }

    busy = {
        "as_of": as_of,
        "synthetic": synthetic,
        "cost_object": {
            "product_id": product_id,
            "product_name": product_name,
            "bom_version": bom_version,
            "price_version": price_version,
            "currency": currency,
            "batch_qty": batch_qty,
            "quoted_price": quoted_price,
        },
        "policy": {"target_margin": target_margin},
        "tree": [
            {
                "node_id": node["node_id"],
                "part_id": node["part_id"],
                "name": node["name"],
                "level": node["level"],
                "parent_id": node["parent_id"],
                "kind": node["kind"],
                "process": node["process"],
                "supplier": node.get("supplier"),
                "qty": node["qty"],
                "std_qty": node["std_qty"],
                "std_price": node.get("std_price"),
                "quote_price": node.get("quote_price"),
                "std_scrap": node.get("std_scrap"),
                "scrap": node.get("scrap"),
                "std_minutes": node.get("std_minutes"),
                "actual_minutes": node.get("actual_minutes"),
                "std_rate": node.get("std_rate"),
                "actual_rate": node.get("actual_rate"),
                "std_cost": node["std_cost"],
                "actual_cost": node["actual_cost"],
                "variance": node["variance"],
                "own_variance": node["own_variance"],
                "parts": node["parts"],
                "children": node["children"],
                "line": _line(node),
            }
            for node in tree
        ],
        "items": items,
        "item_ids": [item["item_id"] for item in items],
        "blocking_ids": [item["item_id"] for item in items if item["blocking"]],
        "composition": parts,
        "totals": {
            "std_cost": std_cost,
            "actual_cost": actual_cost,
            "variance": variance,
            "variance_rate": variance_rate,
            "quoted_price": quoted_price,
            "quoted_margin": quoted_margin,
            "target_margin": target_margin,
        },
        "anchors": {
            "product_id": product_id,
            "product_name": product_name,
            "bom_version": bom_version,
            "price_version": price_version,
            "std_cost_text": f"{_money(std_cost)} 元",
            "actual_cost_text": f"{_money(actual_cost)} 元",
            "variance_text": f"{_money(variance)} 元",
            "rate_text": _pct(variance_rate),
            "blocking_text": f"{blocking} 条",
            "margin_text": _pct(quoted_margin),
            "target_margin_text": _pct(target_margin),
            "level": level,
            "verdict": verdict,
        },
        "counts": counts,
        "level": level,
        "verdict": verdict,
        "trace_text": trace_text,
    }

    numbers: set[float] = set()
    _collect_numbers(busy, numbers)
    busy["allowed_numbers"] = sorted(numbers)
    return busy


def _collect_numbers(value: Any, out: set[float]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        out.add(round(float(value), 4))
        return
    if isinstance(value, str):
        for token in re.findall(r"\d+(?:\.\d+)?", value):
            out.add(round(float(token), 4))
        return
    if isinstance(value, dict):
        for item in value.values():
            _collect_numbers(item, out)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _collect_numbers(item, out)


__all__ = ["FactsError", "build_facts"]
