"""Read-only evidence tools for bom-cost-audit."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

TOOL_VERSION = "1.0"
TOOL_STEP_LIMIT = 5


class ToolError(ValueError):
    """Unknown tool, bad arguments or unavailable object."""


class ToolNotFoundError(ToolError):
    """The requested tool is not registered."""


class ToolArgumentError(ToolError):
    """Arguments do not match the tool contract."""


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _str(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"argument {key} must be a non-empty string")
    return value.strip()


def _only(args: dict[str, Any], keys: tuple[str, ...]) -> None:
    extra = [key for key in args if key not in keys]
    if extra:
        raise ToolArgumentError(f"unexpected arguments: {sorted(extra)}")


class ToolRegistry:
    """Deterministic read-only view over the recomputed BOM cost tree."""

    def __init__(self, facts: dict[str, Any], source_refs: list[dict[str, Any]]) -> None:
        self.facts = facts
        self.source_refs = source_refs
        self._nodes = {row["node_id"]: row for row in facts["tree"]}
        self._items = {row["item_id"]: row for row in facts["items"]}
        self._parts = {row["part_key"]: row for row in facts["composition"]}
        self._tools: dict[str, tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
            "bom_overview": (
                "总览：成本对象、总量、等级、结论与条目编号",
                self._overview,
            ),
            "node_detail": ("按节点编号读取卷积后的标准/实际成本与自身差异", self._node),
            "item_detail": ("按条目编号读取差异类型、证据、锚点与规则", self._item),
            "composition_detail": ("按构成键读取五类差异金额、占比与算式", self._part),
            "supplier_detail": ("按供应商汇总采购节点的差异与用量偏差", self._supplier),
            "process_detail": ("按工序汇总工时、费率与自身差异", self._process),
            "source_lookup": ("按 S 序号读取来源名称与版本", self._source),
        }

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": desc} for name, (desc, _) in sorted(self._tools.items())
        ]

    def call(self, name: Any, args: Any) -> dict[str, Any]:
        if not isinstance(name, str) or name not in self._tools:
            raise ToolNotFoundError(f"unknown tool: {name!r}")
        if not isinstance(args, dict):
            raise ToolArgumentError("arguments must be an object")
        _, handler = self._tools[name]
        observation = handler(args)
        return {
            "tool": name,
            "args": args,
            "observation": observation,
            "observation_sha256": _sha(observation),
        }

    def _overview(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        facts = self.facts
        return {
            "as_of": facts["as_of"],
            "cost_object": dict(facts["cost_object"]),
            "policy": dict(facts["policy"]),
            "counts": dict(facts["counts"]),
            "totals": dict(facts["totals"]),
            "level": facts["level"],
            "verdict": facts["verdict"],
            "anchors": dict(facts["anchors"]),
            "item_ids": list(facts["item_ids"]),
            "blocking_ids": list(facts["blocking_ids"]),
        }

    def _node(self, args: dict[str, Any]) -> dict[str, Any]:
        node_id = _str(args, "node_id")
        _only(args, ("node_id",))
        row = self._nodes.get(node_id)
        if row is None:
            raise ToolArgumentError(f"unknown node_id: {node_id}")
        return dict(row)

    def _item(self, args: dict[str, Any]) -> dict[str, Any]:
        item_id = _str(args, "item_id")
        _only(args, ("item_id",))
        row = self._items.get(item_id)
        if row is None:
            raise ToolArgumentError(f"unknown item_id: {item_id}")
        return dict(row)

    def _part(self, args: dict[str, Any]) -> dict[str, Any]:
        part_key = _str(args, "part_key")
        _only(args, ("part_key",))
        row = self._parts.get(part_key)
        if row is None:
            raise ToolArgumentError(f"unknown part_key: {part_key}")
        return dict(row)

    def _supplier(self, args: dict[str, Any]) -> dict[str, Any]:
        supplier = _str(args, "supplier")
        _only(args, ("supplier",))
        rows = [
            node
            for node in self._nodes.values()
            if node["kind"] == "purchased" and node.get("supplier") == supplier
        ]
        if not rows:
            raise ToolArgumentError(f"unknown supplier: {supplier}")
        return {
            "supplier": supplier,
            "node_count": len(rows),
            "nodes": [
                {
                    "node_id": node["node_id"],
                    "part_id": node["part_id"],
                    "name": node["name"],
                    "variance": node["variance"],
                    "own_variance": node["own_variance"],
                    "parts": dict(node["parts"]),
                    "line": node["line"],
                }
                for node in sorted(rows, key=lambda row: row["node_id"])
            ],
        }

    def _process(self, args: dict[str, Any]) -> dict[str, Any]:
        process = _str(args, "process")
        _only(args, ("process",))
        rows = [node for node in self._nodes.values() if node["process"] == process]
        if not rows:
            raise ToolArgumentError(f"unknown process: {process}")
        return {
            "process": process,
            "node_count": len(rows),
            "nodes": [
                {
                    "node_id": node["node_id"],
                    "part_id": node["part_id"],
                    "name": node["name"],
                    "kind": node["kind"],
                    "variance": node["variance"],
                    "own_variance": node["own_variance"],
                    "actual_minutes": node.get("actual_minutes"),
                    "std_minutes": node.get("std_minutes"),
                    "actual_rate": node.get("actual_rate"),
                    "std_rate": node.get("std_rate"),
                    "line": node["line"],
                }
                for node in sorted(rows, key=lambda row: row["node_id"])
            ],
        }

    def _source(self, args: dict[str, Any]) -> dict[str, Any]:
        source_id = _str(args, "source_id")
        _only(args, ("source_id",))
        if not source_id.startswith("S") or not source_id[1:].isdigit():
            raise ToolArgumentError("source_id must look like S1")
        position = int(source_id[1:]) - 1
        if position < 0 or position >= len(self.source_refs):
            raise ToolArgumentError(f"unknown source: {source_id}")
        return {"source_id": source_id, **self.source_refs[position]}


__all__ = [
    "TOOL_STEP_LIMIT",
    "TOOL_VERSION",
    "ToolArgumentError",
    "ToolError",
    "ToolNotFoundError",
    "ToolRegistry",
]
