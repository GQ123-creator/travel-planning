"""对话式修改：自然语言 → 结构化 ModifyRequest。

设计原则（延续「接口先降级处理」）：
1. 有 Key 时让 LLM 把口语化指令解析成 6 个既定动作之一 + 参数；
2. 无 Key / LLM 失败 / 解析不合法 → 用关键词规则推断，绝不让用户指令丢失；
3. 无法映射到任何动作时，退化为「补充要求」——把原话纳入方案约束，流程不中断。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from app.config import HISTORY_DIR, settings
from app.core.llm import complete
from app.core.parsing import parse_llm_json
from app.models import ChatMessage, ModifyRequest, TravelPlan

MAX_HISTORY = 10
MODIFY_ACTIONS = ("重新规划", "增加景点", "删除景点", "切换节奏", "调整预算", "补充要求")

CHAT_PARSE_PROMPT = """你是旅行方案修改指令解析器。把用户的自然语言指令解析为 JSON，只输出 JSON。
可选 action：重新规划 / 增加景点 / 删除景点 / 切换节奏 / 调整预算 / 补充要求。
字段：action、target（景点名或要求文本）、value（数值或节奏，无则空字符串）。

示例：
"第二天太赶了，换个轻松点的" → {{"action":"切换节奏","target":"","value":"轻松"}}
"把故宫加进行程" → {{"action":"增加景点","target":"故宫","value":""}}
"删掉所有博物馆" → {{"action":"删除景点","target":"博物馆","value":""}}
"预算降到5000以内" → {{"action":"调整预算","target":"","value":"5000"}}
"不想去携程推荐的地方，重新来一份" → {{"action":"重新规划","target":"","value":""}}

用户指令：{message}
"""

# 关键词降级规则：按优先级匹配
_RULES: list[tuple[str, list[str]]] = [
    ("重新规划", ["重新规划", "重新做", "重来", "换一份", "全部重排"]),
    ("调整预算", ["预算", "花费", "多少钱", "太贵", "省钱", "便宜"]),
    ("切换节奏", ["太赶", "轻松", "节奏", "慢一点", "放松", "密集", "紧凑"]),
    ("删除景点", ["删掉", "去掉", "不要", "不想去", "取消", "移除", "不喜欢", "剔除"]),
    ("增加景点", ["加上", "增加", "添加", "加个", "加入", "加进", "想去看看", "也想"]),
]


def _history_path(plan_id: str) -> Path:
    return HISTORY_DIR / f"{plan_id}_chat.json"


def load_history(plan_id: str) -> list[ChatMessage]:
    try:
        path = _history_path(plan_id)
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            return [ChatMessage.model_validate(m) for m in data[-MAX_HISTORY:]]
    except Exception:
        pass
    return []


def save_history(plan_id: str, messages: list[ChatMessage]) -> None:
    try:
        path = _history_path(plan_id)
        path.write_text(
            json.dumps([m.model_dump() for m in messages[-MAX_HISTORY:]], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        print(f"[ChatModify] 对话历史保存失败（不影响修改）：{exc}")


def parse_instruction(message: str, plan: TravelPlan) -> tuple[ModifyRequest, bool]:
    """解析自然语言指令，返回 (修改请求, 是否走了降级规则)。"""
    text = (message or "").strip()
    if not text:
        return ModifyRequest(plan_id=plan.id, action="补充要求", target=""), True

    # LLM 解析（有 Key 时）
    if settings.llm_available:
        try:
            out = complete(CHAT_PARSE_PROMPT.format(message=text))
            data = parse_llm_json(out or "")
            if data:
                action = str(data.get("action", "")).strip()
                if action in MODIFY_ACTIONS:
                    req = ModifyRequest(
                        plan_id=plan.id,
                        action=action,
                        target=str(data.get("target", "")),
                        value=str(data.get("value", "")),
                    )
                    return req, False
        except Exception as exc:
            print(f"[ChatModify] LLM 解析失败，降级关键词规则：{str(exc)[:100]}")

    # 关键词规则降级
    for action, keywords in _RULES:
        if any(k in text for k in keywords):
            target, value = _extract_params(action, text)
            return (
                ModifyRequest(plan_id=plan.id, action=action, target=target, value=value),
                True,
            )
    # 兜底：纳入补充要求
    return ModifyRequest(plan_id=plan.id, action="补充要求", target=text), True


def _extract_params(action: str, text: str) -> tuple[str, str]:
    """从指令中抽取参数，供规则降级使用。"""
    if action == "切换节奏":
        for pace in ("轻松", "密集", "适中"):
            if pace in text:
                return "", pace
        return "", "轻松" if "太赶" in text else "适中"
    if action == "调整预算":
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:元|块|万)?", text)
        if m:
            value = float(m.group(1))
            if "万" in text:
                value *= 10000
            return "", str(int(value))
        return "", ""
    if action in ("增加景点", "删除景点"):
        # 1) 引号内文本最优先
        m = re.search(r"[「\"']([^「\"']+)[」\"']", text)
        if m:
            return m.group(1), ""
        # 2) 常见景点/类型名词
        for kw in ("博物馆", "故宫", "长城", "海边", "公园", "寺庙", "古镇", "熊猫", "迪士尼"):
            if kw in text:
                return kw, ""
        # 3) 「把X加进/加上X/增加X」句式，抽取 2~8 字的名词短语
        m = re.search(r"(?:把|加上|增加|添加|加进|想去)([\u4e00-\u9fff]{2,8}?)(?:加进|进行程|进去|吧|。|，|$)", text)
        if m:
            return m.group(1), ""
        return "", ""
    return "", ""


def build_reply(action: str, target: str, value: str, fell_back: bool) -> str:
    """生成用户可读的助手回复。"""
    mapping = {
        "重新规划": "好的，我按你的新想法重新规划了一份方案。",
        "增加景点": f"已在行程中安排「{target or '你想要的景点'}」，预算同步更新。",
        "删除景点": f"已尝试移除「{target or '相关景点'}」，预算同步更新。",
        "切换节奏": f"已把行程节奏调整为「{value or '轻松'}」。",
        "调整预算": f"已按 {value or '新预算'} 元重新核算并给出省钱建议。",
        "补充要求": f"已记录你的要求：{target or value}。",
    }
    reply = mapping.get(action, "方案已按你的要求更新。")
    if fell_back:
        reply += "（当前按关键词理解你的指令）"
    return reply
