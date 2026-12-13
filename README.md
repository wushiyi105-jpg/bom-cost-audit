# BOM 核价

制造业成本工程。本仓从「制造/供应链」场景的独立任务出发，不做通用聊天壳。

## 当前阶段

阶段 C：只读取证 + tool-or-final 计划 + 20 项门禁 + 多页 UI + BYOK 已实现。
程序按「物料 × 单价 ×（1+损耗）＋工时 × 费率」逐层卷积出标准成本，与报价/结算数据比对出
每个节点的差异，并把差异分解为价差、量差、损耗差、工时差、费率差五类；
运行时模型先调用只读工具读取成本树、差异条目、构成、供应商与工序，再挑出需追查的
物料工序，并写清依据与动作；终稿必须通过 20 项确定性门禁。

## 核心模型任务

> 对成本树差异选择需追查物料工序并解释依据

正式产物：BOM差异追溯单

模型负责取舍、归因与文案；单价、用量、损耗率、工时、费率、差异金额、占比、阈值判定与
等级全部由程序先算，模型不得改写。无模型、超时、非法输出或未知引用时显式失败并保留输入，
不伪造成功。

## 硬事实与来源

物料/工时/损耗 逐层卷积算成本。样例为合成数据，只用于门禁与合成 HTTP 验证，
不代表真实 BOM 或实时价格；正式使用须标注 BOM 版本、价格版本、币种与生效日期。

## 快速开始

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
export BOM_COST_AUDIT_MODEL_BASE_URL=http://127.0.0.1:8000/v1
export BOM_COST_AUDIT_MODEL_API_KEY=synthetic-key
export BOM_COST_AUDIT_MODEL_NAME=synthetic-model
bom_cost_audit run --input examples/bom-cost-audit-case.json
bom_cost_audit agent-run --input examples/bom-cost-audit-case.json
uvicorn bom_cost_audit.iface.web:app --reload
```

- CLI 10 主命令：`intake`、`run`、`show`、`export`、`revise`、`confirm`、`history`、`doctor`、
  `agent-run`、`agent-confirm`；另有 `settings show|save|test|clear` 四个子命令。
- Web 24 个 `@app` 路由：8 个页面路径（首页、工作台、录入、报告、Agent、设置、边界、
  追溯单详情）+ 报告 JSON/改稿/确认/导出 + Agent 执行/确认 + 设置读写/探活 + `/sample`、
  `/healthz`，另有 `/static` 静态挂载。
- 结果落 SQLite（默认 `build/bom-cost-audit.sqlite3`，表 `sheets`），确认后不可改稿。

## 计算口径

- 采购件成本 = 用量 × 单价 ×（1 + 损耗）。
- 装配件成本 = 子件成本合计 + 工时 ÷ 60 × 费率。
- 差异按「先价后量再损耗」顺序分解，父件差异 = 子件差异 + 自身工时差异，全树可加。
- 阈值：价差 12% / 5%，量差 8% / 4%，损耗 2.5 / 1 个百分点，工时 18% / 8%，
  费率 9% / 4%（前者阻断、后者提醒）。
- 等级：差异率 ≤3% 且零阻断且毛利达标为 A；≤8% 且阻断 ≤2 为 B；其余 C（暂停定价）。

## 输入样例

`examples/bom-cost-audit-case.json` 为合成样例：10 个节点、8 个采购件、2 道装配工序，
标准成本 225.88 元、报价成本 245.25 元、差异 19.37 元（8.6%），3 条阻断项。
样例刻意做成「差异最大的节点在二级子件」，让程序必须逐层卷积才能归因。

## 目录

```text
bom_cost_audit/
  domain/       卷积、差异分解、门禁、渲染、SQLite、只读工具、计划与 Agent 编排
  iface/        Typer CLI / FastAPI Web
  templates/    8 页模板（含 base 与追溯单详情）
  static/       样式与三个页面脚本
examples/       合成输入
scripts/        合成 HTTP 证据与 Agent 证据脚本
docs/           商用标准、AI 能力边界、构建状态、页面清单、自检
tests/          契约、事实、模型、门禁、流程与 Agent 测试
```

## 开发边界

- Python 3.10+；依赖用途与运行/开发区分见 `pyproject.toml`。
- 不在仓库内提交真实 Key；`.env.example` 仅列变量名。
- 合成 OpenAI 兼容 HTTP 端点跑通真实模型路径；真实模型效果另行记录。
- 商用标准全文见 `docs/PRODUCT_STANDARD.md`，能力边界见 `docs/AI_CAPABILITIES.md`。

## 作者

Caspian Rhodes · GitHub @wushiyi105-jpg · BurkhardKellie@outlook.com
