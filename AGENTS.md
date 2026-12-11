# AGENTS.md

本仓属于 `next40-20261210`，任务 ID `next40-29-bom-cost-audit-20261210`，阶段 B 基础自检完成。

## 必读

1. `docs/PRODUCT_STANDARD.md`：立项与商用交付标准。
2. `docs/AI_CAPABILITIES.md`：本仓模型任务、规则边界与当前阶段证据。
3. `docs/BUILD_STATUS.md`：当前构建事实，不得把阶段 B 写成阶段 C 完成。

## 工程入口

- CLI：`python -m bom_cost_audit run --input examples/bom-cost-audit-case.json`
- Web：`uvicorn bom_cost_audit.iface.web:app`
- 测试：`pytest -q`
- 静态检查：`ruff check .`
- 编译：`python -m compileall -q bom_cost_audit tests scripts`
- 合成证据：`BOM_COST_AUDIT_SYNTHETIC_EVIDENCE=build/synthetic-http-evidence.json python scripts/synthetic_evidence.py`

## 硬约束

- 模型必须参与正式核心结果；规则只完成可复算硬事实，不能假装模型成功。
- 金额、比率、阈值、资格等硬条件不能被模型改写；门禁只校验不改写。
- 无 Key、超时、非法输出、未知引用时保留失败状态和输入草稿。
- 选中项必须来自候选，必须覆盖全部阻断项，首条为金额最大的阻断项。
- 差异分解口径固定为先价后量再损耗，工时拆时间与费率；改动口径须同步改测试与文档。
- 不使用真实 Key 提交或截图；合成端点与真实模型效果分开记录。
- 不 fork、不导入第三方仓库历史、不复制成品改标。
