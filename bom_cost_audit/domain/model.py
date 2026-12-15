"""Runtime model client for the BOM variance trace sheet."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from bom_cost_audit.domain import spec

SYSTEM_PROMPT = """你是制造企业的成本工程师助手：程序已按多层 BOM 把物料、工时与损耗
逐层卷积成标准成本，并与报价/结算数据比对出每个节点的差异金额、差异占比与阈值判定。
你的核心任务是：从候选差异节点中挑出真正需要追查的物料与工序，并写清追查依据。

硬规则：
1. findings 写 4-6 条，item_id 必须取自输入 candidate_ids，不得自创、改名或合并；
   必须覆盖全部 blocking_ids。顺序即追查顺序：阻断项排在前、提醒项排在后，
   第一条必须是输入 top_blocking 指定的金额最大的阻断项。
2. reason_code 与 value_text 必须照抄该条目在输入里的值，不得改写金额、比率或损耗。
3. attribution 写 20-100 字，说明这项差异从哪来（报价上涨、用量超图纸、损耗超工艺、
   工时超节拍或费率超工价），必须原样包含该条目的 amount_text、share_text 与
   deviation_text 三个锚点，不得引入新数字，也不得下"虚报""必须索赔"这类结论。
4. action 写 10-120 字，给成本工程师可执行的追查动作：须包含索取、核对、复核、查询、
   追查、调取、实测、函证、盘点、审阅、比对中的至少一个动作词，带要核对的数字，
   并点名该条目的供应商或工序。
5. evidence 必须照抄该条目的 evidence，不得改写原文。
6. note 写 20-100 字，说明判断边界与向谁核实，并带上该条目 item_id。
7. composition 必须与输入 composition 一一对应：part_key、label、amount_text 照抄，
   顺序一致；explanation 写 40-120 字，说明该类差异集中在哪些节点、可用什么动作压降。
8. summary 写 150-450 字，必须原样包含：产品编号与 BOM 版本、标准成本、报价成本、
   差异金额、差异率、阻断条数、追查项数、等级。你只做取舍与解释，不改成本、占比、
   阈值判定与等级，不承诺报价结果，也不替企业决定是否索赔。
9. checks 写 2-4 条 15-80 字，risks 写 2-3 条 20-100 字，不得出现报价承诺或做账话术。"""


class ModelConfigError(RuntimeError):
    """Raised when runtime model configuration is missing."""


class ModelTimeout(RuntimeError):
    """Raised when the model call times out."""


class ModelHTTPError(RuntimeError):
    """Raised when the model endpoint returns a non-2xx response."""


class ModelOutputError(RuntimeError):
    """Raised when the model output cannot be parsed as the expected envelope."""


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    api_key: str
    model: str
    timeout: float = 60.0

    @classmethod
    def from_env(cls) -> ModelConfig:
        base_url = os.environ.get("BOM_COST_AUDIT_MODEL_BASE_URL", "").strip()
        api_key = os.environ.get("BOM_COST_AUDIT_MODEL_API_KEY", "").strip()
        model = os.environ.get("BOM_COST_AUDIT_MODEL_NAME", "").strip()
        if not base_url or not api_key or not model:
            raise ModelConfigError(
                "BOM_COST_AUDIT_MODEL_BASE_URL / BOM_COST_AUDIT_MODEL_API_KEY / "
                "BOM_COST_AUDIT_MODEL_NAME must be set"
            )
        timeout = float(os.environ.get("BOM_COST_AUDIT_MODEL_TIMEOUT", "60") or 60)
        return cls(base_url=base_url, api_key=api_key, model=model, timeout=timeout)


def resolve_config() -> ModelConfig:
    """Resolve the effective per-field configuration on every call."""
    from bom_cost_audit.domain.ai_settings import effective_config

    return effective_config()


class HttpTransport:
    """Single-shot JSON POST to an OpenAI-compatible chat endpoint."""

    def __init__(self, config: ModelConfig) -> None:
        self.config = config
        self.requests_made = 0

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = self.config.api_key.strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def post(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        payload = json.dumps(
            {"model": self.config.model, "messages": messages, "temperature": 0.2},
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            self.config.base_url.rstrip("/") + "/chat/completions",
            data=payload,
            headers=self._headers(),
            method="POST",
        )
        self.requests_made += 1
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                body = response.read().decode("utf-8")
        except TimeoutError as exc:
            raise ModelTimeout("model call timed out") from exc
        except urllib.error.HTTPError as exc:
            raise ModelHTTPError(f"model endpoint returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise ModelHTTPError(f"model endpoint unreachable: {exc.reason}") from exc
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise ModelOutputError("model response is not JSON") from exc


def build_messages(facts: dict[str, Any]) -> list[dict[str, str]]:
    cost_object = facts["cost_object"]
    top_blocking = next(
        item for item in facts["items"] if item["item_id"] == facts["blocking_ids"][0]
    )
    payload = {
        "as_of": facts["as_of"],
        "cost_object": cost_object,
        "policy": facts["policy"],
        "totals": facts["totals"],
        "level": facts["level"],
        "verdict": facts["verdict"],
        "counts": facts["counts"],
        "items": [
            {
                "item_id": item["item_id"],
                "node_id": item["node_id"],
                "part_id": item["part_id"],
                "name": item["name"],
                "kind": item["kind"],
                "reason_code": item["reason_code"],
                "rule_code": item["rule_code"],
                "blocking": item["blocking"],
                "process": item["process"],
                "supplier": item["supplier"],
                "amount_text": item["amount_text"],
                "share_text": item["share_text"],
                "deviation_text": item["anchors"][2],
                "value_text": item["value_text"],
                "evidence": item["evidence"],
            }
            for item in facts["items"]
        ],
        "candidate_ids": list(facts["item_ids"]),
        "blocking_ids": list(facts["blocking_ids"]),
        "top_blocking": top_blocking["item_id"],
        "composition": [
            {
                "part_key": part["part_key"],
                "label": part["label"],
                "amount_text": part["amount_text"],
                "share_text": part["share_text"],
                "formula": part["formula"],
            }
            for part in facts["composition"]
        ],
        "anchors": facts["anchors"],
        "output_schema": {
            "summary": "string",
            "findings": [
                {
                    "item_id": "string",
                    "reason_code": "string",
                    "attribution": "string",
                    "value_text": "string",
                    "action": "string",
                    "evidence": "string",
                    "note": "string",
                }
            ],
            "composition": [
                {
                    "part_key": "string",
                    "label": "string",
                    "explanation": "string",
                    "amount_text": "string",
                }
            ],
            "checks": ["string"],
            "risks": ["string"],
        },
    }
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "下面是程序算出的多层成本树、差异分解、候选追查项与差异构成，"
                "请只输出 JSON 对象，不要输出其他文字：\n"
                + json.dumps(payload, ensure_ascii=False, indent=2)
            ),
        },
    ]


def parse_envelope(payload: dict[str, Any]) -> str:
    try:
        choices = payload["choices"]
        content = choices[0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelOutputError("response misses choices[0].message.content") from exc
    if not isinstance(content, str) or not content.strip():
        raise ModelOutputError("model content is empty")
    return content.strip()


def parse_output(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1])
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelOutputError("model content is not a JSON object") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("model output must be a JSON object")
    missing = [key for key in spec.OUTPUT_KEYS if key not in data]
    if missing:
        raise ModelOutputError(f"model output misses keys: {missing}")
    for key in ("findings", "composition", "checks", "risks"):
        if not isinstance(data[key], list):
            raise ModelOutputError(f"{key} must be an array")
    if not isinstance(data["summary"], str):
        raise ModelOutputError("summary must be a string")
    return data


def generate(config: ModelConfig, facts: dict[str, Any]) -> tuple[dict[str, Any], int]:
    transport = HttpTransport(config)
    raw = transport.post(build_messages(facts))
    output = parse_output(parse_envelope(raw))
    return output, transport.requests_made


def probe_model(config: ModelConfig | None = None) -> dict[str, Any]:
    """Send one minimal request to verify the runtime model configuration."""
    config = config or resolve_config()
    transport = HttpTransport(config)
    envelope = transport.post(
        [{"role": "user", "content": '只回复 {"status":"ok"}，不要输出其他文字。'}]
    )
    content = parse_envelope(envelope)
    return {"status": "ok", "detail": content[:80], "requests": transport.requests_made}
