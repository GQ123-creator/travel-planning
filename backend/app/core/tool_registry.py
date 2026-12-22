"""工具注册表：把五类工具包装成 OpenAI Function Calling Schema 并统一分发。

设计目标：
1. 模型通过 standard tools 参数选择工具，注册表负责参数校验与执行；
2. 每次调用返回 ToolCallRecord，前端可展示完整工具调用链；
3. 工具执行失败不抛异常，返回 ok=False 的结果，由 ReAct 循环决定重试或降级。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from app.core.parsing import to_day_plan
from app.models import ToolCallRecord, TravelRequest
from app.tools.budget import budget_tool
from app.tools.distance import distance_tool
from app.tools.popularity import popularity_tool
from app.tools.validator import validator_tool
from app.tools.weather import weather_tool

# 工具执行所需的运行时上下文（景点候选、行程等由 ReAct 循环注入）
ToolContext = dict[str, Any]


def _schema(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


class ToolRegistry:
    """工具注册表单例。"""

    def __init__(self) -> None:
        self._handlers: dict[str, Callable[[dict, ToolContext], Any]] = {}
        self._schemas: list[dict] = []
        self._register_defaults()

    def _add(self, schema: dict, handler: Callable[[dict, ToolContext], Any]) -> None:
        self._schemas.append(schema)
        self._handlers[schema["function"]["name"]] = handler

    def _register_defaults(self) -> None:
        self._add(
            _schema(
                "search_knowledge",
                "检索旅行攻略知识，返回景点/美食/住宿/避坑相关片段。规划前应优先调用以获取真实素材。",
                {
                    "query": {"type": "string", "description": "检索关键词，如『成都 美食 避坑』"},
                    "city": {"type": "string", "description": "限定城市，为空表示不限"},
                    "top_k": {"type": "integer", "description": "返回条数，默认6", "default": 6},
                },
                ["query"],
            ),
            lambda args, ctx: [
                {"source": h.source, "category": h.category, "content": h.content, "score": h.score}
                for h in ctx["knowledge"].search(
                    args["query"], top_k=int(args.get("top_k", 6)), city=args.get("city", "")
                )
            ],
        )

        self._add(
            _schema(
                "query_weather",
                "查询目的地出行日期的天气、温度与游玩建议。",
                {
                    "city": {"type": "string", "description": "目的地城市"},
                    "date": {"type": "string", "description": "出行日期 YYYY-MM-DD，可为空"},
                },
                ["city"],
            ),
            lambda args, ctx: weather_tool.query(args["city"], args.get("date", "")),
        )

        self._add(
            _schema(
                "plan_transport",
                "估算出发地到目的地的城际交通时长与单程人均费用。",
                {
                    "origin": {"type": "string", "description": "出发城市"},
                    "destination": {"type": "string", "description": "目的城市"},
                    "mode": {"type": "string", "description": "交通方式：高铁/飞机/自驾/不限", "default": "高铁"},
                },
                ["origin", "destination"],
            ),
            lambda args, ctx: distance_tool.plan_route(
                args["origin"], args["destination"], args.get("mode", "高铁")
            ),
        )

        self._add(
            _schema(
                "rank_attractions",
                "按出行偏好、预算与节奏对候选景点打分排序，返回推荐景点列表。",
                {
                    "top_n": {"type": "integer", "description": "返回景点数量，默认12", "default": 12}
                },
                [],
            ),
            lambda args, ctx: [
                {
                    "name": a.name,
                    "city": a.city,
                    "category": a.category,
                    "ticket": a.ticket,
                    "duration": a.duration,
                    "open_time": a.open_time,
                    "area": a.area,
                    "description": a.description,
                    "score": s,
                }
                for a, s in popularity_tool.rank(
                    ctx["attractions"], ctx["request"], ctx["daily_budget"], top_n=int(args.get("top_n", 12))
                )
            ],
        )

        self._add(
            _schema(
                "calculate_budget",
                "核算行程总预算，返回各分项金额、是否超预算与省钱建议。",
                {
                    "ticket_total": {"type": "number", "description": "单人门票合计"},
                    "transport_cost": {"type": "number", "description": "城际单程人均费用"},
                },
                ["ticket_total", "transport_cost"],
            ),
            lambda args, ctx: budget_tool.calculate(
                ctx["request"],
                float(args["ticket_total"]),
                float(args["transport_cost"]),
            ).model_dump(),
        )

        self._add(
            _schema(
                "validate_itinerary",
                "校验每日行程的强度、预算、跨区与天气匹配，返回问题列表。提交方案前必须调用。",
                {
                    "daily_plans": {"type": "array", "description": "每日行程数组", "items": {"type": "object"}}
                },
                ["daily_plans"],
            ),
            lambda args, ctx: self._validate(args, ctx),
        )

    def _validate(self, args: dict, ctx: ToolContext) -> dict:
        """把模型给的行程 JSON 还原为 DayPlan 后调用校验工具。"""
        plans = [
            to_day_plan(raw, default_day=idx + 1)
            for idx, raw in enumerate(args.get("daily_plans", []))
            if isinstance(raw, dict)
        ]
        request: TravelRequest = ctx["request"]
        issues = validator_tool.check(plans, request, ctx.get("weather"))
        return {"issues": issues, "acceptable": validator_tool.is_acceptable(issues), "days": len(plans)}

    def schemas(self) -> list[dict]:
        """返回 OpenAI 兼容的 tools 参数。"""
        return list(self._schemas)

    def names(self) -> list[str]:
        return list(self._handlers)

    def dispatch(self, name: str, arguments: dict, ctx: ToolContext) -> ToolCallRecord:
        """执行工具调用，任何异常都转成 ok=False 的记录，不中断 ReAct 循环。"""
        handler = self._handlers.get(name)
        if handler is None:
            return ToolCallRecord(tool=name, arguments=arguments, result=f"未知工具：{name}", ok=False)
        try:
            result = handler(arguments, ctx)
            text = json.dumps(result, ensure_ascii=False, default=str)
            return ToolCallRecord(tool=name, arguments=arguments, result=text[:2000], ok=True)
        except Exception as exc:  # 参数错误/数据缺失时交由模型自行修正
            return ToolCallRecord(tool=name, arguments=arguments, result=f"工具执行失败：{exc}", ok=False)


tool_registry = ToolRegistry()
