# BOM Cost Audit

BOM 核价 (manufacturing cost engineering). This repository is an independent task tool for the
"manufacturing / supply chain" domain, not a generic chat wrapper.

## Stage

Stage B: multi-level BOM roll-up, runtime-model triage and 20 gates are implemented.
The program rolls up standard cost from quantity × price × (1 + scrap) plus labor hours × rate,
compares it with quoted or settled data, and splits every node variance into price, usage, scrap,
labor-time and labor-rate parts. The runtime model selects the materials and processes that need
investigation and writes the reasoning and follow-up actions.

Core model task: pick the material/process items to investigate from the cost-tree variance and
explain the evidence. Amounts, ratios, thresholds and the A/B/C level stay deterministic.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
export BOM_COST_AUDIT_MODEL_BASE_URL=http://127.0.0.1:8000/v1
export BOM_COST_AUDIT_MODEL_API_KEY=synthetic-key
export BOM_COST_AUDIT_MODEL_NAME=synthetic-model
bom_cost_audit run --input examples/bom-cost-audit-case.json
uvicorn bom_cost_audit.iface.web:app --reload
```

- CLI: `intake`, `run`, `show`, `export`, `revise`, `confirm`, `history`, `doctor`.
- Web: `GET /`, `POST /intake`, `POST /reports`, `GET /reports`, `GET /reports/{id}`,
  `GET /reports/{id}/page`, `GET /reports/{id}/sheet`, `POST /reports/{id}/edits`,
  `POST /reports/{id}/confirm`, `GET /sample`, `GET /healthz`.
- Results are stored in SQLite (`build/bom-cost-audit.sqlite3`, table `sheets`).

## Rules

- Purchased node cost = qty × price × (1 + scrap).
- Assembly node cost = child cost sum + hours ÷ 60 × rate.
- Variance is decomposed in price → usage → scrap order; parent variance equals child variance
  plus its own labor variance, so the whole tree adds up.
- Blocking thresholds: price 12%, usage 8%, scrap 2.5pp, labor time 18%, labor rate 9%.
- Level A: variance rate ≤ 3%, no blocking item and margin on target. Level B: ≤ 8% with at most
  two blocking items. Otherwise C, which pauses pricing until the trace is complete.

## Sample

`examples/bom-cost-audit-case.json` is synthetic: 10 nodes, 8 purchased parts and 2 assembly
operations, standard cost 225.88, quoted cost 245.25, variance 19.37 (8.6%) and 3 blocking items.
The largest variance sits on a level-2 child, so the roll-up has to walk the tree.

## Author

Caspian Rhodes · GitHub @wushiyi105-jpg · BurkhardKellie@outlook.com
