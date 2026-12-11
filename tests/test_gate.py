"""Gate tests: every one of the 20 checks can actually fail."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from bom_cost_audit.domain import spec
from bom_cost_audit.domain.gate import check_output
from tests.fixture_model import valid_output


def _base(facts: dict[str, Any]) -> dict[str, Any]:
    return valid_output(facts)


def _long_summary(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["summary"] = output["summary"] + "核对说明" * 100


def _drop_finding(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"] = output["findings"][:3]


def _short_attribution(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][0]["attribution"] = "太短了"


def _short_action(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][0]["action"] = "核对"


def _short_explanation(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["composition"][0]["explanation"] = "太短"


def _unknown_item(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][-1]["item_id"] = "PR-09"


def _drop_blocking(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"] = [item for item in output["findings"] if item["item_id"] != "TM-01"]


def _bad_reason(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][0]["reason_code"] = "SOMETHING_ELSE"


def _bad_value(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][0]["value_text"] = "随便写的口径"


def _drop_std_cost(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["summary"] = output["summary"].replace(
        f"标准成本 {facts['anchors']['std_cost_text']}", "标准成本"
    )


def _drop_rate(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["summary"] = output["summary"].replace(
        f"差异率 {facts['anchors']['rate_text']}", "差异率"
    )


def _drop_blocking_count(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["summary"] = output["summary"].replace(
        f"阻断 {facts['anchors']['blocking_text']}", "阻断"
    )


def _no_anchor(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][0]["attribution"] = "这项差异偏大，需要采购与工艺一起复核后再定价。"


def _bad_evidence(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][0]["evidence"] = "丝杆"


def _bad_note(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][0]["note"] = "边界说明"


def _forbidden(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["checks"][0] = output["checks"][0] + "，保证无差异。"


def _no_digit_action(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["findings"][0]["action"] = "核对报价单与调价函后确认价格口径"


def _watch_first(output: dict[str, Any], facts: dict[str, Any]) -> None:
    findings = output["findings"]
    findings.insert(0, findings.pop())


def _unknown_number(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["checks"][0] = output["checks"][0] + "，预计 13 个工作日回复。"


def _bad_part_amount(output: dict[str, Any], facts: dict[str, Any]) -> None:
    output["composition"][0]["amount_text"] = (
        output["composition"][0]["amount_text"] + "整"
    )


MUTATIONS: dict[str, Callable[[dict[str, Any], dict[str, Any]], None]] = {
    "G1-1": _long_summary,
    "G1-2": _drop_finding,
    "G1-3": _short_attribution,
    "G1-4": _short_action,
    "G1-5": _short_explanation,
    "G2-1": _unknown_item,
    "G2-2": _drop_blocking,
    "G2-3": _bad_reason,
    "G2-4": _bad_value,
    "G3-1": _drop_std_cost,
    "G3-2": _drop_rate,
    "G3-3": _drop_blocking_count,
    "G3-4": _no_anchor,
    "G4-1": _bad_evidence,
    "G4-2": _bad_note,
    "G5-1": _forbidden,
    "G6-1": _no_digit_action,
    "G6-2": _watch_first,
    "G7-1": _unknown_number,
    "G7-2": _bad_part_amount,
}


def test_baseline_passes_every_gate(sample_facts: dict[str, Any]) -> None:
    gate = check_output(_base(sample_facts), sample_facts)
    assert gate["passed"], gate["messages"]
    assert gate["checks_count"] == 20
    assert gate["failed"] == []


def test_mutation_table_covers_all_ids() -> None:
    assert sorted(MUTATIONS) == sorted(spec.CHECK_IDS)
    assert len(spec.CHECK_IDS) == spec.GATE_CHECKS == 20


@pytest.mark.parametrize("check_id", sorted(MUTATIONS))
def test_each_mutation_hits_its_gate(check_id: str, sample_facts: dict[str, Any]) -> None:
    output = _base(sample_facts)
    MUTATIONS[check_id](output, sample_facts)
    gate = check_output(output, sample_facts)
    assert check_id in gate["failed"], gate["messages"]


def test_empty_payload_fails_loudly(sample_facts: dict[str, Any]) -> None:
    gate = check_output({}, sample_facts)
    assert gate["passed"] is False
    assert "G1-1" in gate["failed"]
    assert gate["checks_count"] == 20


def test_partial_damage_stays_isolated(sample_facts: dict[str, Any]) -> None:
    output = _base(sample_facts)
    output["findings"][1]["note"] = "太短"
    gate = check_output(output, sample_facts)
    assert gate["failed"] == ["G4-2"]
