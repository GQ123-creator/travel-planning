"""模型输出解析：把大模型返回的 JSON 与行程结构安全转换为领域模型。

集中一处实现，供 ReAct 引擎、工具注册表、意图解析、对话修改共用，
避免多处各写一份导致边界行为不一致。
"""

from __future__ import annotations

import json
import re

from app.models import ActivityItem, DayPlan

PERIOD_FIELD = {"morning": "上午", "afternoon": "下午", "evening": "晚上"}


def parse_llm_json(text: str) -> dict | None:
    """从模型输出中提取 JSON 对象，兼容 ```json 代码块与前后缀文字；失败返回 None。"""
    if not text:
        return None
    cleaned = re.sub(r"^```(?:json)?", "", text.strip(), flags=re.MULTILINE).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    try:
        data = json.loads(cleaned)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def to_activity(raw: dict, key: str) -> ActivityItem | None:
    """把一天内单个时段字典安全转为 ActivityItem，非法则返回 None。"""
    item = raw.get(key)
    if not isinstance(item, dict) or not str(item.get("title", "")).strip():
        return None
    try:
        return ActivityItem(
            period=PERIOD_FIELD[key],
            title=str(item["title"]).strip(),
            location=str(item.get("location", "")),
            duration=float(item.get("duration", 1.5)),
            cost=float(item.get("cost", 0)),
            category=str(item.get("category", "")),
            note=str(item.get("note", "")),
        )
    except (ValueError, TypeError, KeyError):
        return None


def to_day_plan(raw: dict, default_day: int = 1) -> DayPlan:
    """把模型给出的一天行程字典转为 DayPlan，字段缺失或非法时使用安全默认值。"""
    try:
        day = int(raw.get("day", default_day))
    except (TypeError, ValueError):
        day = default_day
    meals = raw.get("meals", [])
    return DayPlan(
        day=day,
        theme=str(raw.get("theme", "")),
        morning=to_activity(raw, "morning"),
        afternoon=to_activity(raw, "afternoon"),
        evening=to_activity(raw, "evening"),
        meals=[str(m) for m in meals if isinstance(m, str)] if isinstance(meals, list) else [],
        hotel_area=str(raw.get("hotel_area", "")),
        transport_note=str(raw.get("transport_note", "")),
    )
