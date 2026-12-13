"""Generate a synthetic agent evidence file for CI artifacts."""

from __future__ import annotations

import json
import os
from pathlib import Path

from bom_cost_audit.domain.agent import run_agent_report
from bom_cost_audit.domain.facts import build_facts
from bom_cost_audit.domain.store import SheetStore
from tests.fixture_model import valid_output

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    case = json.loads((ROOT / "examples" / "bom-cost-audit-case.json").read_text("utf-8"))
    facts = build_facts(case)
    node_id = facts["tree"][0]["node_id"]
    steps = [
        {"action": "tool", "tool": "bom_overview", "args": {}, "reason": "先读总览"},
        {
            "action": "tool",
            "tool": "node_detail",
            "args": {"node_id": node_id},
            "reason": "核对根节点卷积",
        },
        {"action": "final", "output": valid_output(facts), "reason": "给出追查项与构成解释"},
    ]

    def decide(state: dict, trace: list[dict]) -> dict:
        return steps[len(trace)]

    os.environ.setdefault("BOM_COST_AUDIT_DB", "build/agent-evidence.sqlite3")
    os.environ.setdefault("BOM_COST_AUDIT_AGENT_EVIDENCE", "build/agent-evidence.json")
    store = SheetStore(ROOT / "build" / "agent-evidence.sqlite3")
    record = run_agent_report(case, decide=decide, store=store)
    print(record["report_id"], record["plan_sha256"], record["final_sha256"])


if __name__ == "__main__":
    main()
