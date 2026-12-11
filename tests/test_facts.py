"""Facts tests: cost roll-up, variance attribution and trace items."""
from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from bom_cost_audit.domain import spec
from bom_cost_audit.domain.facts import FactsError, build_facts

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "bom-cost-audit-case.json"


def _case() -> dict[str, Any]:
    return copy.deepcopy(json.loads(SAMPLE.read_text(encoding="utf-8")))


def _by_id(facts: dict[str, Any], item_id: str) -> dict[str, Any]:
    return next(item for item in facts["items"] if item["item_id"] == item_id)


def _node(case: dict[str, Any], node_id: str) -> dict[str, Any]:
    return next(node for node in case["facts"]["nodes"] if node["node_id"] == node_id)


def test_sample_counts(sample_facts: dict[str, Any]) -> None:
    counts = sample_facts["counts"]
    assert counts["nodes"] == 10
    assert counts["purchased"] == 8
    assert counts["assembly"] == 2
    assert counts["candidates"] == 8
    assert counts["items"] == 8
    assert counts["blocking"] == 3
    assert counts["watch"] == 5
    assert counts["parts"] == 5
    assert counts["rules"] == 5


def test_sample_totals(sample_facts: dict[str, Any]) -> None:
    totals = sample_facts["totals"]
    assert totals["std_cost"] == pytest.approx(225.881, abs=0.001)
    assert totals["actual_cost"] == pytest.approx(245.2509, abs=0.01)
    assert totals["variance"] == pytest.approx(19.37, abs=0.01)
    assert totals["variance_rate"] == pytest.approx(0.0858, abs=0.001)
    assert sample_facts["level"] == "C"
    assert sample_facts["verdict"] == "暂停定价，先完成成本追溯"


def test_tree_variance_is_additive(sample_facts: dict[str, Any]) -> None:
    owned = sum(node["own_variance"] for node in sample_facts["tree"])
    assert owned == pytest.approx(sample_facts["totals"]["variance"], abs=0.01)
    for node in sample_facts["tree"]:
        assert node["variance"] == pytest.approx(node["actual_cost"] - node["std_cost"], abs=1e-9)
        assert node["own_variance"] == pytest.approx(sum(node["parts"].values()), abs=1e-9)


def test_parent_includes_child_variance(sample_facts: dict[str, Any]) -> None:
    tree = {node["node_id"]: node for node in sample_facts["tree"]}
    kids = tree["ND-100"]["children"]
    assert "ND-210" in kids
    child_sum = sum(tree[kid]["variance"] for kid in kids)
    assert tree["ND-100"]["variance"] == pytest.approx(
        child_sum + tree["ND-100"]["own_variance"], abs=0.01
    )


def test_item_ids_and_order(sample_facts: dict[str, Any]) -> None:
    assert sample_facts["item_ids"] == [
        "PR-01",
        "TM-01",
        "SC-01",
        "PR-02",
        "TM-02",
        "PR-03",
        "PR-04",
        "PR-05",
    ]
    assert sample_facts["blocking_ids"] == ["PR-01", "TM-01", "SC-01"]


def test_blocking_flags(sample_facts: dict[str, Any]) -> None:
    assert _by_id(sample_facts, "PR-01")["blocking"] is True
    assert _by_id(sample_facts, "TM-01")["blocking"] is True
    assert _by_id(sample_facts, "SC-01")["blocking"] is True
    assert _by_id(sample_facts, "PR-02")["blocking"] is False
    assert _by_id(sample_facts, "TM-02")["blocking"] is False


def test_price_item_carries_price_anchors(sample_facts: dict[str, Any]) -> None:
    item = _by_id(sample_facts, "PR-01")
    assert item["node_id"] == "ND-301"
    assert item["supplier"] == "合成精工"
    assert item["amount_text"] == "7.57 元"
    assert item["anchors"] == ["7.57 元", "39.1%", "17.9%"]
    assert "49.5 元" in item["value_text"]


def test_scrap_item_counts_percentage_points(sample_facts: dict[str, Any]) -> None:
    item = _by_id(sample_facts, "SC-01")
    assert item["node_id"] == "ND-302"
    assert item["anchors"][2] == "3.0 个百分点"
    assert "允许 3.0%" in item["value_text"]


def test_time_item_carries_minutes(sample_facts: dict[str, Any]) -> None:
    item = _by_id(sample_facts, "TM-01")
    assert item["node_id"] == "ND-100"
    assert item["process"] == "总装"
    assert "21.5 分钟" in item["value_text"]
    assert item["anchors"][2] == "19.4%"


def test_every_item_evidence_is_traceable(sample_facts: dict[str, Any]) -> None:
    for item in sample_facts["items"]:
        assert item["evidence"] in sample_facts["trace_text"]
        assert spec.LIMITS["evidence"][0] <= len(item["evidence"])
        assert len(item["evidence"]) <= spec.LIMITS["evidence"][1]


def test_composition_adds_to_total(sample_facts: dict[str, Any]) -> None:
    parts = sample_facts["composition"]
    assert [part["part_key"] for part in parts] == list(spec.PART_ORDER)
    assert sum(part["amount"] for part in parts) == pytest.approx(
        sample_facts["totals"]["variance"], abs=0.01
    )
    assert parts[0]["amount_text"] == "10.50 元"
    assert parts[0]["share_text"] == "54.2%"
    assert parts[3]["amount_text"] == "5.08 元"


def test_zero_variance_nodes_are_not_candidates(sample_facts: dict[str, Any]) -> None:
    nodes = {item["node_id"] for item in sample_facts["items"]}
    assert "ND-220" not in nodes
    assert "ND-250" not in nodes


def test_watch_thresholds_do_not_block(sample_facts: dict[str, Any]) -> None:
    assert _by_id(sample_facts, "PR-02")["flags"] == [spec.KIND_PRICE]
    assert _by_id(sample_facts, "TM-02")["flags"] == [spec.KIND_TIME, spec.KIND_RATE]
    assert _by_id(sample_facts, "TM-02")["blocking"] is False


def test_qty_only_item_uses_qty_kind() -> None:
    case = _case()
    _node(case, "ND-302")["scrap"] = 0.03
    facts = build_facts(case)
    item = next(entry for entry in facts["items"] if entry["node_id"] == "ND-302")
    assert item["kind"] == spec.KIND_QTY
    assert item["blocking"] is False
    assert facts["counts"]["qty"] == 1


def test_price_threshold_boundary_is_blocking() -> None:
    case = _case()
    _node(case, "ND-230")["quote_price"] = 26.88
    facts = build_facts(case)
    item = next(entry for entry in facts["items"] if entry["node_id"] == "ND-230")
    assert item["blocking"] is True


def test_scrap_boundary_is_blocking() -> None:
    case = _case()
    _node(case, "ND-240")["scrap"] = 0.075
    facts = build_facts(case)
    item = next(entry for entry in facts["items"] if entry["node_id"] == "ND-240")
    assert item["blocking"] is True


def test_rate_variance_item_appears() -> None:
    case = _case()
    node = _node(case, "ND-100")
    node["actual_minutes"] = node["std_minutes"]
    node["actual_rate"] = 72
    facts = build_facts(case)
    item = next(
        entry
        for entry in facts["items"]
        if entry["node_id"] == "ND-100" and entry["kind"] == spec.KIND_RATE
    )
    assert item["blocking"] is True
    assert facts["counts"]["rate"] == 1


def test_margin_gate_decides_between_b_and_c() -> None:
    case = _case()
    for node in case["facts"]["nodes"]:
        if node["kind"] == "purchased":
            node["quote_price"] = node["std_price"]
            node["qty"] = node["std_qty"]
            node["scrap"] = node["std_scrap"]
        else:
            node["actual_minutes"] = node["std_minutes"]
            node["actual_rate"] = node["std_rate"]
    facts = build_facts(case)
    assert facts["totals"]["variance"] == pytest.approx(0.0, abs=1e-9)
    assert facts["level"] == "B"
    assert facts["verdict"] == "需追查后再定价"

    case["facts"]["cost_object"]["quoted_price"] = 200.0
    facts = build_facts(case)
    assert facts["totals"]["quoted_margin"] < 0.18 - 0.05
    assert facts["level"] == "C"


def test_allowed_numbers_cover_key_values(sample_facts: dict[str, Any]) -> None:
    allowed = set(sample_facts["allowed_numbers"])
    for value in (19.37, 225.88, 245.25, 8.6, 7.57, 17.9, 39.1):
        assert value in allowed


def _drop_nodes(case: dict[str, Any]) -> None:
    case["facts"].pop("nodes")


def _two_nodes(case: dict[str, Any]) -> None:
    case["facts"]["nodes"] = case["facts"]["nodes"][:2]


def _duplicate_node(case: dict[str, Any]) -> None:
    case["facts"]["nodes"][1]["node_id"] = "ND-100"


def _unknown_parent(case: dict[str, Any]) -> None:
    case["facts"]["nodes"][1]["parent_id"] = "ND-999"


def _two_roots(case: dict[str, Any]) -> None:
    case["facts"]["nodes"][1]["parent_id"] = None


def _missing_price(case: dict[str, Any]) -> None:
    _node(case, "ND-301").pop("quote_price")


def _bad_kind(case: dict[str, Any]) -> None:
    _node(case, "ND-210")["kind"] = "outsourced"


def _assembly_without_child(case: dict[str, Any]) -> None:
    case["facts"]["nodes"].append(
        {
            "node_id": "ND-400",
            "part_id": "SYN-SUB-400",
            "name": "空装配",
            "level": 2,
            "parent_id": "ND-100",
            "kind": "assembly",
            "process": "测试",
            "std_qty": 1,
            "qty": 1,
            "std_minutes": 1,
            "actual_minutes": 1,
            "std_rate": 50,
            "actual_rate": 50,
        }
    )


def _cycle(case: dict[str, Any]) -> None:
    _node(case, "ND-210")["parent_id"] = "ND-302"
    _node(case, "ND-302")["parent_id"] = "ND-210"


def _zero_price(case: dict[str, Any]) -> None:
    _node(case, "ND-301")["std_price"] = 0


def _bad_scrap(case: dict[str, Any]) -> None:
    _node(case, "ND-301")["scrap"] = 0.95


def _root_not_assembly(case: dict[str, Any]) -> None:
    _node(case, "ND-100")["kind"] = "purchased"


INVALID: list[tuple[str, Callable[[dict[str, Any]], None], str]] = [
    ("no-nodes", _drop_nodes, "nodes"),
    ("two-nodes", _two_nodes, "at least three"),
    ("duplicate-node", _duplicate_node, "duplicate node_id"),
    ("unknown-parent", _unknown_parent, "unknown parent_id"),
    ("two-roots", _two_roots, "exactly one root"),
    ("missing-price", _missing_price, "quote_price"),
    ("bad-kind", _bad_kind, "kind"),
    ("assembly-no-child", _assembly_without_child, "at least one child"),
    ("cycle", _cycle, "cycle"),
    ("zero-price", _zero_price, "std_price"),
    ("bad-scrap", _bad_scrap, "scrap rate"),
    ("root-not-assembly", _root_not_assembly, "root node must be an assembly"),
]


@pytest.mark.parametrize("name,change,message", INVALID, ids=[row[0] for row in INVALID])
def test_invalid_cases_are_rejected(
    name: str, change: Callable[[dict[str, Any]], None], message: str
) -> None:
    case = _case()
    change(case)
    with pytest.raises(FactsError) as excinfo:
        build_facts(case)
    assert message in str(excinfo.value)


def test_missing_cost_object_field_is_rejected() -> None:
    case = _case()
    case["facts"]["cost_object"].pop("bom_version")
    with pytest.raises(FactsError) as excinfo:
        build_facts(case)
    assert "bom_version" in str(excinfo.value)
