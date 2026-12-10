# BOM 核价

制造业成本工程. This repository is an independent task tool for the "制造/供应链" domain, not a generic chat wrapper.

## Stage

Stage A: original repository skeleton. The runtime model path is not implemented yet. The CLI and Web entry points currently validate input, summarize deterministic facts, and emit a `model_pending` draft only. Stage B will add the real model call, confirmation, persistence, and export.

## Core model task

> 对成本树差异选择需追查物料工序并解释依据

Formal artifact: BOM差异追溯单

The model performs semantic judgement, evidence selection, attribution, routing, or generation. Amounts, ratios, thresholds, and eligibility are computed by code first and cannot be rewritten by the model. Missing model configuration, timeouts, invalid output, and unknown references keep an explicit failure state; they never fabricate success.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m bom_cost_audit intake --input examples/bom-cost-audit-case.json --out draft.json
uvicorn bom_cost_audit.iface.web:app --reload
```

## Author

Luo Zhizhi · GitHub @wushiyi105-jpg · 15071889700
