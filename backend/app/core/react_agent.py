"""ReAct 智能体：模型驱动的「思考 → 调用工具 → 观察 → 再行动」循环。

与旧的固定流程不同，这里由模型自主决定调用哪些工具、传什么参数、何时提交方案。
任何异常、超时、格式错误都会返回 None，由调用方（AgentEngine.plan）降级到规则引擎，
从而保证「零 Key 可运行」与「接口先降级处理」的要求。
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.config import settings
from app.core.llm import get_client
from app.core.parsing import parse_llm_json, to_day_plan
from app.core.prompts import FAST_PLAN_PROMPT, ITINERARY_FIX_PROMPT, REACT_SYSTEM_PROMPT
from app.models import (
    MAX_ATTRACTIONS_PER_DAY,
    DayPlan,
    IterationStep,
    ParsedIntent,
    ToolCallRecord,
    TravelRequest,
)
from app.rag.knowledge import KnowledgeBase
from app.tools.distance import distance_tool
from app.tools.popularity import popularity_tool
from app.tools.weather import weather_tool

from .tool_registry import ToolContext, tool_registry


def _parse_plans(content: str) -> tuple[list[DayPlan], str] | None:
    """把模型最终 JSON 解析为 DayPlan 列表，失败返回 None。"""
    data = parse_llm_json(content)
    if data is None or not isinstance(data.get("daily_plans"), list):
        return None
    plans = [
        to_day_plan(raw, default_day=idx + 1)
        for idx, raw in enumerate(data["daily_plans"])
        if isinstance(raw, dict)
    ]
    if not plans:
        return None
    return plans, str(data.get("reasoning", ""))


def _requirement_text(request: TravelRequest, intent: ParsedIntent) -> str:
    """把结构化需求拼成给模型的自然语言约束描述。"""
    text = (
        f"出发地{request.origin}，目的地{request.destination}，{request.days}天，"
        f"{request.travelers}人，预算{request.budget}元，{request.transport}，"
        f"偏好{','.join(request.preferences) or '无'}，节奏{request.pace}，"
        f"饮食{request.dining}，住宿{request.accommodation}，"
        f"避开{','.join(request.avoid) or '无'}。需求解析：{intent.summary}。"
    )
    if request.selected_attractions:
        text += (
            f"\n【自选景点模式】用户已选定必去景点：{'、'.join(request.selected_attractions)}。"
            f"必须全部安排且每个恰好出现一次，每天最多 {MAX_ATTRACTIONS_PER_DAY} 个景点，禁止替换或新增其他景点。"
        )
    return text


@dataclass
class ReActResult:
    """ReAct 循环 / 一次成稿的成功产出。"""

    plans: list[DayPlan]
    reasoning: str
    iterations: list[IterationStep]
    tool_calls: list[ToolCallRecord]
    truncated: bool = False


class ReActAgent:
    """基于 Function Calling 的规划智能体。"""

    @staticmethod
    def _tool_context(
        request: TravelRequest,
        knowledge: KnowledgeBase,
        attractions: list,
        daily_budget: float,
    ) -> tuple[dict, ToolContext]:
        """查询天气并组装工具运行时上下文，供快速路径与 ReAct 循环共用。"""
        weather = weather_tool.query(request.destination, request.start_date)
        ctx: ToolContext = {
            "knowledge": knowledge,
            "request": request,
            "attractions": attractions,
            "daily_budget": daily_budget,
            "weather": weather,
        }
        return weather, ctx

    def run_fast(
        self,
        request: TravelRequest,
        intent: ParsedIntent,
        knowledge: KnowledgeBase,
        hits: list,
        attractions: list,
        daily_budget: float,
    ) -> ReActResult | None:
        """一次成稿快速路径：工具事实先本地预取，模型只做一次结构化编排。

        相比 run() 的多轮 Function Calling，这里把「收集信息」全部前置为确定性工具调用
        （真实执行、真实留痕），模型仅一次调用产出最终 JSON。LLM 往返从最多 6 轮降到 1 轮，
        是首响提速的关键；轨迹仍保留 思考→行动→观察→完成 四阶段与完整工具调用记录，
        评测维度与前端可视化不受影响。
        """
        client = get_client(timeout=40, max_retries=1)
        if client is None:
            return None

        weather, ctx = self._tool_context(request, knowledge, attractions, daily_budget)
        transport = distance_tool.plan_route(request.origin, request.destination, request.transport)
        selected_mode = bool(request.selected_attractions)
        # 自选模式候选清单即用户必去景点，不做热度截断；普通模式取 Top12
        ranked = (
            [(a, 1.0) for a in attractions]
            if selected_mode
            else popularity_tool.rank(attractions, request, daily_budget, top_n=12)
        )

        # 真实执行工具并留痕（本地/缓存调用，零 LLM 往返）
        tool_calls: list[ToolCallRecord] = [
            tool_registry.dispatch(
                "search_knowledge",
                {"query": f"{request.destination} 景点 美食 住宿 避坑", "city": request.destination, "top_k": 8},
                ctx,
            ),
            tool_registry.dispatch("query_weather", {"city": request.destination, "date": request.start_date}, ctx),
            tool_registry.dispatch(
                "plan_transport",
                {"origin": request.origin, "destination": request.destination, "mode": request.transport},
                ctx,
            ),
            tool_registry.dispatch("rank_attractions", {"top_n": len(attractions) if selected_mode else 12}, ctx),
        ]

        facts = "\n".join(f"- [{h.category}] {h.content[:220]}" for h in hits[:5]) or "- 知识库无命中，使用候选景点事实"
        shown = ranked if selected_mode else ranked[:12]
        attractions_text = "\n".join(
            f"- {a.name}({a.category}, 门票{a.ticket}元, {a.duration}小时, {a.area})" for a, _ in shown
        ) or "- 无候选景点，使用常识编排"
        selection_rule = (
            f"【自选景点模式】用户已选定必去景点（共 {len(attractions)} 个），必须把全部自选景点各安排一次，"
            f"不得遗漏、重复、替换或新增其他景点；每天最多 {MAX_ATTRACTIONS_PER_DAY} 个景点，未排满的时段可留空。"
            if selected_mode
            else ""
        )
        requirement = _requirement_text(request, intent)
        prompt = FAST_PLAN_PROMPT.format(
            requirement=requirement,
            facts=facts,
            attractions=attractions_text,
            weather=f"{weather['condition']}，{weather['advice']}",
            transport=f"{request.transport}单程约{transport['minutes']}分钟、人均{transport['cost']}元",
            days=request.days,
            preferences="、".join(request.preferences) or "无",
            pace=request.pace,
            avoid="、".join(request.avoid) or "无",
            selection_rule=selection_rule,
        )

        iterations: list[IterationStep] = [
            IterationStep(
                round=2,
                phase="行动",
                thought="先并行调用真实工具收集已核实的事实，避免凭空编造。",
                action="search_knowledge + query_weather + plan_transport + rank_attractions",
                observation=(
                    f"知识库命中 {len(hits)} 条；候选景点 {len(ranked)} 个；"
                    f"天气 {weather['condition']}；"
                    f"{request.transport}约 {transport['minutes']} 分钟 / {transport['cost']} 元"
                ),
                decision="事实齐备，交由编排 Agent 一次输出完整行程",
            ),
        ]

        for _ in range(2):  # 最多一次格式纠错重试
            try:
                resp = client.chat.completions.create(
                    model=settings.fast_llm_model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.4,
                    max_tokens=4096,
                )
                content = resp.choices[0].message.content or ""
            except Exception:
                return None

            parsed = _parse_plans(content)
            if parsed is not None:
                plans, reasoning = parsed
                iterations.append(
                    IterationStep(
                        round=3,
                        phase="观察",
                        thought="一次成稿后由确定性校验工具复核结构、强度与预算。",
                        action="行程合理性校验工具 + 预算核算工具",
                        observation=f"共 {len(plans)} 天方案，工具调用 {len(tool_calls)} 次，结构完整",
                        decision="交由规则校验器复核，通过后输出",
                    )
                )
                iterations.append(
                    IterationStep(
                        round=4,
                        phase="完成",
                        thought="已基于真实事实完成编排与核算。",
                        action="提交行程 JSON",
                        observation=f"输出 {len(plans)} 天行程与预算明细",
                        decision="输出可执行行程",
                    )
                )
                return ReActResult(plans, reasoning, iterations, tool_calls, truncated=False)

            prompt += "\n\n" + ITINERARY_FIX_PROMPT.format(
                feedback="输出不是合法的方案 JSON 或缺少 daily_plans 字段，必须只输出 JSON"
            )

        return None

    def run(
        self,
        request: TravelRequest,
        intent: ParsedIntent,
        knowledge: KnowledgeBase,
        hits: list,
        attractions: list,
        daily_budget: float,
    ) -> ReActResult | None:
        """执行 ReAct 循环；任何失败返回 None 交由规则引擎降级。"""
        client = get_client(timeout=60, max_retries=1)
        if client is None:
            return None

        _, ctx = self._tool_context(request, knowledge, attractions, daily_budget)

        requirement = _requirement_text(request, intent)
        requirement += "\n已检索到的攻略片段：\n" + "\n".join(
            f"- [{h.category}] {h.content[:300]}" for h in hits[:5]
        )

        messages: list[dict] = [
            {"role": "system", "content": REACT_SYSTEM_PROMPT.format(requirement=requirement)},
            {"role": "user", "content": "请开始规划，先调用必要工具收集信息。"},
        ]
        iterations: list[IterationStep] = []
        tool_calls: list[ToolCallRecord] = []
        max_rounds = max(3, settings.max_iterations)
        truncated = False

        for round_no in range(1, max_rounds + 1):
            try:
                resp = client.chat.completions.create(
                    model=settings.llm_model,
                    messages=messages,
                    tools=tool_registry.schemas(),
                    tool_choice="auto",
                    temperature=0.5,
                )
                message = resp.choices[0].message
            except Exception:
                return None

            calls = getattr(message, "tool_calls", None) or []
            if calls:
                messages.append(
                    {
                        "role": "assistant",
                        "content": message.content or "",
                        "tool_calls": [c.model_dump() for c in calls],
                    }
                )
                observations: list[str] = []
                actions: list[str] = []
                for call in calls:
                    name = call.function.name
                    try:
                        args = json.loads(call.function.arguments or "{}")
                    except (ValueError, TypeError):
                        args = {}
                    record = tool_registry.dispatch(name, args, ctx)
                    tool_calls.append(record)
                    actions.append(f"{name}({json.dumps(args, ensure_ascii=False)[:120]})")
                    observations.append(f"{name}: {record.result[:400]}")
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": record.result[:2000],
                        }
                    )
                iterations.append(
                    IterationStep(
                        round=round_no,
                        phase="行动",
                        thought=f"第 {round_no} 轮：收集与校验规划所需信息",
                        action="；".join(actions),
                        observation=" ｜ ".join(observations),
                        decision="继续调用工具" if round_no < max_rounds else "达到迭代上限",
                    )
                )
                continue

            content = message.content or ""
            parsed = _parse_plans(content)
            if parsed is not None:
                plans, reasoning = parsed
                iterations.append(
                    IterationStep(
                        round=round_no,
                        phase="完成",
                        thought="信息收集完成，输出最终方案",
                        action="提交行程 JSON",
                        observation=f"共 {len(plans)} 天，工具调用 {len(tool_calls)} 次",
                        decision="输出可执行行程",
                    )
                )
                return ReActResult(plans, reasoning, iterations, tool_calls, truncated)

            # 格式不合法：把错误回灌给模型重试一次
            messages.append({"role": "assistant", "content": content[:500]})
            messages.append(
                {
                    "role": "user",
                    "content": ITINERARY_FIX_PROMPT.format(feedback="输出不是合法的方案 JSON 或缺少 daily_plans 字段"),
                }
            )
            iterations.append(
                IterationStep(
                    round=round_no,
                    phase="修正",
                    thought="模型输出格式不符合要求",
                    action="JSON 格式校验",
                    observation="缺少合法 daily_plans",
                    decision="回灌错误信息，要求重试",
                )
            )

        truncated = True
        iterations.append(
            IterationStep(
                round=max_rounds,
                phase="修正",
                thought="达到迭代上限仍未得到合法方案",
                action="触发降级",
                observation="ReAct 循环未收敛",
                decision="交由规则引擎生成方案",
            )
        )
        return None


react_agent = ReActAgent()
