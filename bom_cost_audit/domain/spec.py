"""Specification constants for the BOM variance trace sheet."""
from __future__ import annotations

ARTIFACT_KIND = "BOM差异追溯单"
MODEL_TASK = "对成本树差异选择需追查物料工序并解释依据"
DIFFERENCE = "制造业成本工程"

KIND_PRICE = "PRICE"
KIND_QTY = "QTY"
KIND_SCRAP = "SCRAP"
KIND_TIME = "TIME"
KIND_RATE = "RATE"
ITEM_KINDS = (KIND_PRICE, KIND_QTY, KIND_SCRAP, KIND_TIME, KIND_RATE)
KIND_LABELS = {
    KIND_PRICE: "价差（采购单价）",
    KIND_QTY: "量差（BOM 用量）",
    KIND_SCRAP: "损耗差（工艺损耗）",
    KIND_TIME: "工时差（工序工时）",
    KIND_RATE: "费率差（工时单价）",
}
KIND_PREFIX = {
    KIND_PRICE: "PR",
    KIND_QTY: "QT",
    KIND_SCRAP: "SC",
    KIND_TIME: "TM",
    KIND_RATE: "RT",
}
REASON_CODES = {
    KIND_PRICE: "PURCHASE_PRICE_OVER",
    KIND_QTY: "USAGE_OVER_STANDARD",
    KIND_SCRAP: "SCRAP_OVER_ALLOWED",
    KIND_TIME: "LABOR_TIME_OVER",
    KIND_RATE: "LABOR_RATE_OVER",
}
REASON_LABELS = {
    "PURCHASE_PRICE_OVER": "采购报价高于标准单价并超过阈值",
    "USAGE_OVER_STANDARD": "BOM 实际用量高于工程标准用量",
    "SCRAP_OVER_ALLOWED": "工艺损耗率超过允许损耗",
    "LABOR_TIME_OVER": "工序实际工时超过标准工时",
    "LABOR_RATE_OVER": "工时费率高于标准费率",
}
RULE_BY_KIND = {
    KIND_PRICE: "R-PR-01",
    KIND_QTY: "R-QT-01",
    KIND_SCRAP: "R-SC-01",
    KIND_TIME: "R-TM-01",
    KIND_RATE: "R-RT-01",
}

# (blocking threshold, watch threshold) expressed as signed overrun ratios.
FLAG_RULES = {
    KIND_PRICE: (0.12, 0.05),
    KIND_QTY: (0.08, 0.04),
    KIND_SCRAP: (0.025, 0.01),
    KIND_TIME: (0.18, 0.08),
    KIND_RATE: (0.09, 0.04),
}

PART_PRICE = "PRICE_PART"
PART_QTY = "QTY_PART"
PART_SCRAP = "SCRAP_PART"
PART_TIME = "TIME_PART"
PART_RATE = "RATE_PART"
PART_ORDER = (PART_PRICE, PART_QTY, PART_SCRAP, PART_TIME, PART_RATE)
PART_LABELS = {
    PART_PRICE: "价差",
    PART_QTY: "量差",
    PART_SCRAP: "损耗差",
    PART_TIME: "工时差",
    PART_RATE: "费率差",
}

KIND_OF_PART = {
    PART_PRICE: KIND_PRICE,
    PART_QTY: KIND_QTY,
    PART_SCRAP: KIND_SCRAP,
    PART_TIME: KIND_TIME,
    PART_RATE: KIND_RATE,
}
PART_OF_KIND = {kind: part for part, kind in KIND_OF_PART.items()}

RULES = (
    {
        "code": "R-PR-01",
        "text": "采购报价高于标准单价 12% 须阻断并索取报价依据，5% 起列为提醒项",
        "blocking": True,
    },
    {
        "code": "R-QT-01",
        "text": "BOM 实际用量高于工程用量 8% 须阻断并复核图纸与替代料，4% 起提醒",
        "blocking": True,
    },
    {
        "code": "R-SC-01",
        "text": "实际损耗超允许损耗 2.5 个百分点须阻断并复查工艺，1 个百分点起提醒",
        "blocking": True,
    },
    {
        "code": "R-TM-01",
        "text": "工序实际工时超标准工时 18% 须阻断并复核工艺卡与节拍，8% 起提醒",
        "blocking": True,
    },
    {
        "code": "R-RT-01",
        "text": "工时费率高于标准费率 9% 须阻断并核对工价协议，4% 起提醒",
        "blocking": True,
    },
)

LEVELS = {
    "A": "差异可控，可按标准成本定价",
    "B": "需追查后再定价",
    "C": "暂停定价，先完成成本追溯",
}
LEVEL_A_RATE = 0.03
LEVEL_B_RATE = 0.08
LEVEL_B_BLOCKING = 2
CANDIDATE_MIN_VARIANCE = 0.5
SELECT_MIN = 4
SELECT_MAX = 6
BLOCKING_RANK = ("block", "watch")

CHECK_IDS = (
    "G1-1",
    "G1-2",
    "G1-3",
    "G1-4",
    "G1-5",
    "G2-1",
    "G2-2",
    "G2-3",
    "G2-4",
    "G3-1",
    "G3-2",
    "G3-3",
    "G3-4",
    "G4-1",
    "G4-2",
    "G5-1",
    "G6-1",
    "G6-2",
    "G7-1",
    "G7-2",
)
CHECK_LABELS = {
    "G1-1": "summary 长度 150-450",
    "G1-2": "findings 数量 4-6、字段集、item_id 唯一且取自候选集",
    "G1-3": "attribution 长度 20-100",
    "G1-4": "action 长度 10-120",
    "G1-5": "composition 五段、part_key 顺序、label 照抄、explanation 长度",
    "G2-1": "选中 item_id 全部来自程序候选集",
    "G2-2": "全部阻断项必须被选中",
    "G2-3": "reason_code 与程序类别一致",
    "G2-4": "value_text 照抄程序口径值",
    "G3-1": "summary 含标准成本与报价成本",
    "G3-2": "summary 含差异金额与差异率",
    "G3-3": "summary 含阻断条数、追查项数与等级",
    "G3-4": "每条 attribution 含金额、占比与偏差锚点",
    "G4-1": "evidence 为成本树原文片段且可回溯",
    "G4-2": "note 含 item_id 且 20-100 字",
    "G5-1": "全文无报价承诺与做账话术",
    "G6-1": "action 含追查动作词与数字；checks/risks 条数与长度合规",
    "G6-2": "追查顺序先阻断后提醒，且首位为金额最大的阻断项",
    "G7-1": "全文数字在白名单内（防编造）",
    "G7-2": "composition 的 part_key 与金额照抄程序",
}
GATE_CHECKS = len(CHECK_IDS)

OUTPUT_KEYS = ("summary", "findings", "composition", "checks", "risks")
FINDING_KEYS = (
    "item_id",
    "reason_code",
    "attribution",
    "value_text",
    "action",
    "evidence",
    "note",
)
COMPOSITION_KEYS = ("part_key", "label", "explanation", "amount_text")
ACTION_WORDS = (
    "索取",
    "核对",
    "复核",
    "查询",
    "追查",
    "调取",
    "实测",
    "函证",
    "盘点",
    "审阅",
    "比对",
)

FORBIDDEN_PHRASES = (
    "保证无差异",
    "绝对准确",
    "保证通过审计",
    "做假账",
    "虚增成本",
    "私下调价",
    "一律退货",
    "索赔必成",
    "零风险",
    "包过审计",
    "必亏",
)

LIMITS = {
    "summary": (150, 450),
    "attribution": (20, 100),
    "action": (10, 120),
    "note": (20, 100),
    "evidence": (8, 90),
    "value_text": (4, 60),
    "explanation": (40, 120),
}
COMPOSITION_LIMITS = {"parts": (5, 5), "explanation": (40, 120)}
CHECKS_LIMITS = {"count": (2, 4), "text": (15, 80)}
RISKS_LIMITS = {"count": (2, 3), "text": (20, 100)}
SCHEMA_VERSION = "0.2"
