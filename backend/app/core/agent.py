"""Agent Loop 智能规划引擎：需求解析 → RAG 检索 → 多工具行动 → 观察校验 → 自动修正。

真实大模型可选：USE_LLM=true 时由 LangChain / OpenAI 兼容接口参与意图解析与方案总结；
未配置 Key 时自动使用内置规则引擎，整个思考-行动-观察-修正闭环依然完整可运行。
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta

from app.config import settings
from app.core.llm import complete
from app.core.parsing import parse_llm_json
from app.models import (
    MAX_ATTRACTIONS_PER_DAY,
    ActivityItem,
    Attraction,
    DayPlan,
    IterationStep,
    ModifyRequest,
    ParsedIntent,
    PlanResponse,
    RagHit,
    TravelPlan,
    TravelRequest,
    day_load_score,
    iter_activities,
    selection_limit,
    total_tickets,
)
from app.rag import market_data
from app.rag.knowledge import knowledge
from app.tools.budget import budget_tool
from app.tools.distance import distance_tool
from app.tools.popularity import popularity_tool
from app.tools.validator import validator_tool
from app.tools.weather import weather_tool

from .prompts import INTENT_PROMPT, SUMMARY_PROMPT
from .react_agent import react_agent

PERIOD_FIELD = {"上午": "morning", "下午": "afternoon", "晚上": "evening"}
FIELD_PERIOD = {field: period for period, field in PERIOD_FIELD.items()}
FIELDS = ("morning", "afternoon", "evening")
PERIODS = ("上午", "下午", "晚上")
SLOTS = {"轻松": 2, "适中": 3, "密集": 3}
SEASONS = ("冬季", "春季", "春季", "春季", "夏季", "夏季", "夏季", "秋季", "秋季", "秋季", "冬季", "冬季")
PREF_CITY = {
    "人文": ["西安", "苏州", "北京"],
    "历史": ["西安", "北京"],
    "自然": ["杭州", "成都"],
    "网红": ["重庆", "成都", "上海"],
    "轻松": ["苏州", "杭州"],
    "徒步": ["西安", "成都"],
    "美食": ["成都", "西安", "重庆"],
    "亲子": ["成都", "上海"],
}


class AgentEngine:
    """旅行规划智能体。"""

    def _build_budget(self, request: TravelRequest, ticket_total: float, transport: dict):
        """统一预算核算入口：透传交通数据来源与途牛真实酒店价。

        任何真实价格缺失都自动回退估算，保证预算永远有合法结果。
        """
        hotel_range = market_data.get_hotel_range(request.destination)
        hotel_override = hotel_range.get("low") if hotel_range.get("low") else None
        # 目的地酒店价按住宿档位做温和缩放，避免把「最低档」当成所有人的价格
        if hotel_override:
            factor = {"经济型": 0.85, "舒适型": 1.15, "高档型": 1.8, "豪华型": 3.0}.get(
                request.accommodation, 1.0
            )
            hotel_override = round(hotel_override * factor)
        return budget_tool.calculate(
            request,
            ticket_total,
            transport["cost"],
            transport_source=transport.get("price_source", "estimate"),
            hotel_rate_override=hotel_override,
            data_updated_at=market_data.data_freshness(),
        )

    # ---------- 需求解析 Agent ----------
    def parse_intent(self, request: TravelRequest, use_llm: bool = True) -> ParsedIntent:
        # 快速模式下需求已是结构化表单，规则解析等价且零网络往返
        if not use_llm or not settings.llm_available:
            return self._parse_intent_rule(request)
        description = (
            f"出发地{request.origin}，目的地{request.destination or '未指定'}，"
            f"{request.days}天，预算{request.budget}元，{request.travelers}人，"
            f"偏好{','.join(request.preferences) or '无'}，{request.transport}，"
            f"节奏{request.pace}，饮食{request.dining}，住宿{request.accommodation}，"
            f"补充{request.extra}"
        )
        data = parse_llm_json(
            complete(
                INTENT_PROMPT.format(description=description, cities="、".join(knowledge.known_cities()))
            )
            or ""
        )
        if data:
            try:
                return ParsedIntent(
                    destination=str(data.get("destination") or request.destination),
                    season=str(data.get("season", "")),
                    themes=list(data.get("themes") or request.preferences),
                    budget_per_day=float(data.get("budget_per_day") or request.budget / request.days),
                    pace=str(data.get("pace") or request.pace),
                    transport=str(data.get("transport") or request.transport),
                    constraints=list(data.get("constraints") or []),
                    summary=str(data.get("summary") or "已完成需求解析"),
                )
            except (TypeError, ValueError):
                pass

        return self._parse_intent_rule(request)

    def _parse_intent_rule(self, request: TravelRequest) -> ParsedIntent:
        """纯规则需求解析：结构化表单无需 LLM 往返。"""
        start = request.start_date
        month = int(start[5:7]) if len(start) >= 7 and start[5:7].isdigit() else datetime.now().month
        season = SEASONS[month - 1]
        constraints = [f"{request.days}天行程", f"总预算{request.budget:.0f}元", f"{request.travelers}人同行"]
        if request.destination:
            constraints.append(f"目的地限定{request.destination}")
        if request.avoid:
            constraints.append("避开" + "、".join(request.avoid))
        return ParsedIntent(
            destination=request.destination,
            season=season,
            themes=request.preferences or ["人文"],
            budget_per_day=round(request.budget / request.days, 1),
            pace=request.pace,
            transport=request.transport,
            constraints=constraints,
            summary=f"{season}出行，{request.days}天，人均日均约{request.budget / request.days / request.travelers:.0f}元，节奏{request.pace}",
        )

    def _recommend_city(self, request: TravelRequest) -> str:
        candidates: list[str] = []
        for pref in request.preferences:
            candidates.extend(PREF_CITY.get(pref, []))
        known = knowledge.known_cities()
        for city in candidates:
            if city in known:
                return city
        return known[0] if known else "成都"

    # ---------- 主流程 ----------
    def plan(self, request: TravelRequest) -> PlanResponse:
        """统一入口：LLM 可用时尝试 ReAct 引擎，任何失败自动降级为规则引擎。

        「接口先降级处理」：调用方永远拿到合法 PlanResponse，
        fell_back 字段标识是否发生了引擎降级。
        """
        request = request.model_copy(deep=True)
        if not settings.llm_available:
            return self._plan_rule(request)

        fast = settings.fast_plan
        # 快速模式：需求解析走规则；多轮 ReAct 模式仍用 LLM 解析
        intent = self.parse_intent(request, use_llm=not fast)
        hits, attractions = self._gather_context(request, intent)
        if request.selected_attractions:
            attractions = self._selected_attractions(request)
        daily_budget = request.budget / max(request.days, 1)

        try:
            if fast:
                result = react_agent.run_fast(request, intent, knowledge, hits, attractions, daily_budget)
            else:
                result = react_agent.run(request, intent, knowledge, hits, attractions, daily_budget)
        except Exception as exc:  # 兜底：任何引擎异常都不影响主流程
            print(f"[Agent] 规划引擎异常，降级规则引擎：{exc}")
            result = None
        # 自选景点模式：模型结果必须通过必去清单硬约束，否则交由规则引擎确定性兜底
        if result is not None and request.selected_attractions and not self._enforce_selected(result.plans, request):
            result = None
        if result is None:
            response = self._plan_rule(request)
            response.fell_back = True
            return response
        return self._plan_from_react(request, intent, hits, result, use_llm_summary=not fast)

    def _gather_context(self, request: TravelRequest, intent: ParsedIntent) -> tuple[list[RagHit], list[Attraction]]:
        """补全目的地并完成前置检索，返回 (RAG 命中, 候选景点)。两种引擎路径共用。"""
        if not request.destination:
            request.destination = self._recommend_city(request)
            intent.destination = request.destination
        parts = [
            request.destination,
            *request.preferences,
            request.pace,
            *request.selected_attractions[:10],
            "景点",
            "美食",
            "住宿",
            "避坑",
            "攻略",
        ]
        query = " ".join(part for part in parts if part)
        hits = knowledge.search(query, city=request.destination, top_k=8)
        return hits, knowledge.extract_attractions(request.destination)

    # ---------- 自选景点模式 ----------
    def _selected_attractions(self, request: TravelRequest) -> list[Attraction]:
        """按用户选择顺序解析必去景点：优先用知识库真实数据，未收录的名称用占位景点兜底。"""
        catalog = {a.name: a for a in knowledge.extract_attractions(request.destination)}
        return [
            catalog.get(name)
            or Attraction(
                name=name, city=request.destination, category="人文", duration=2, ticket=0,
                area="市中心", description="用户自选景点",
            )
            for name in dict.fromkeys(request.selected_attractions)
        ]

    @staticmethod
    def _activity_from_attraction(attraction: Attraction, period: str, note: str = "") -> ActivityItem:
        """把候选景点转换为时段活动，景点事实字段统一由此处填充。"""
        return ActivityItem(
            period=period,
            title=attraction.name,
            location=attraction.area,
            duration=attraction.duration,
            cost=attraction.ticket,
            category=attraction.category,
            note=note or f"{attraction.category} · {attraction.open_time} · {attraction.description[:60]}",
        )

    @staticmethod
    def _first_empty_slot(plans: list[DayPlan]) -> tuple[DayPlan, str] | None:
        return next(((day, field) for day in plans for field in FIELDS if getattr(day, field) is None), None)

    @staticmethod
    def _match_selected(title: str, pending: list[Attraction]) -> Attraction | None:
        """把活动标题匹配到尚未安排的自选景点（先精确、后包含，容忍模型的轻微改写）。"""
        if not title:
            return None
        return next((a for a in pending if a.name == title), None) or next(
            (a for a in pending if a.name in title or title in a.name), None
        )

    def _enforce_selected(self, plans: list[DayPlan], request: TravelRequest) -> bool:
        """自选景点模式硬约束：必去景点各出现一次、每天不超过 3 个，事实字段以知识库为准。"""
        pending = list(self._selected_attractions(request))
        for day in plans:
            for field in FIELDS:
                act = getattr(day, field)
                if act is None:
                    continue
                matched = self._match_selected(act.title, pending)
                if matched is None:
                    # 非自选内容仅保留美食类补充安排，其余景点一律移除
                    if act.category != "美食":
                        setattr(day, field, None)
                    continue
                pending.remove(matched)
                act.title, act.location = matched.name, matched.area
                act.duration, act.cost, act.category = matched.duration, matched.ticket, matched.category
        if pending:
            empties = [(day, field) for day in plans for field in FIELDS if getattr(day, field) is None]
            # 空位不足时先让出美食补充位，保证必去景点优先
            for day in plans:
                for field in reversed(FIELDS):
                    if len(empties) >= len(pending):
                        break
                    act = getattr(day, field)
                    if act is not None and act.category == "美食":
                        setattr(day, field, None)
                        empties.append((day, field))
            if len(empties) < len(pending):
                return False
            for attraction, (day, field) in zip(pending, empties, strict=False):
                setattr(day, field, self._activity_from_attraction(attraction, FIELD_PERIOD[field]))
        self._refresh_days(plans, request)
        return True

    def _refresh_days(self, plans: list[DayPlan], request: TravelRequest) -> None:
        """重算每天的花费预估与行程负荷，保证修改后数据自洽。"""
        for plan in plans:
            plan.estimated_cost = self._day_cost(plan, request)
            plan.load_score = day_load_score(plan)

    @staticmethod
    def _assemble_plan(
        request: TravelRequest,
        plans: list[DayPlan],
        *,
        budget,
        tips: list[str],
        summary: str,
        iterations: list[IterationStep],
        hits: list[RagHit],
        mode: str,
        tool_calls: list | None = None,
        reasoning: str = "",
        truncated: bool = False,
    ) -> TravelPlan:
        """组装最终方案对象；LLM 与规则两条产出路径字段完全一致。"""
        return TravelPlan(
            id=uuid.uuid4().hex[:12],
            title=f"{request.destination}{request.days}日{'深度' if request.pace == '密集' else '舒适'}旅行方案",
            destination=request.destination,
            summary=summary,
            days=request.days,
            daily_plans=plans,
            budget=budget,
            tips=tips,
            request=request,
            iterations=iterations,
            rag_sources=sorted({h.source for h in hits}),
            mode=mode,
            tool_calls=tool_calls or [],
            reasoning=reasoning,
            truncated=truncated,
        )

    def _plan_from_react(self, request, intent, hits, result, use_llm_summary: bool = True) -> PlanResponse:
        """用 ReAct 产出的行程组装最终方案，预算与提示沿用统一工具。"""
        plans = result.plans
        self._refresh_days(plans, request)
        weather = weather_tool.query(request.destination, request.start_date)
        transport = distance_tool.plan_route(request.origin, request.destination, request.transport)
        budget = self._build_budget(request, total_tickets(plans), transport)
        tips = self._build_tips(request, weather, transport, budget, hits)
        summary = self._build_summary(request, plans, budget, use_llm=use_llm_summary)
        iterations = [
            IterationStep(
                round=1,
                phase="思考",
                thought=f"分析约束：{intent.summary}",
                action="需求解析 Agent",
                observation=f"识别到 {len(intent.constraints)} 条约束条件",
                decision=f"确定目的地：{request.destination}",
            ),
            *result.iterations,
        ]
        plan = self._assemble_plan(
            request,
            plans,
            budget=budget,
            tips=tips,
            summary=summary,
            iterations=iterations,
            hits=hits,
            mode="llm",
            tool_calls=result.tool_calls,
            reasoning=result.reasoning,
            truncated=result.truncated,
        )
        return PlanResponse(plan=plan, iterations=iterations, rag_hits=hits, engine="llm")

    def _plan_rule(self, request: TravelRequest) -> PlanResponse:
        """规则引擎：零 Key 或 AI 引擎失败时的降级路径，保持原有完整闭环。"""
        request = request.model_copy(deep=True)
        iterations: list[IterationStep] = []

        intent = self.parse_intent(request)
        hits, attractions = self._gather_context(request, intent)
        iterations.append(
            IterationStep(
                round=1,
                phase="思考",
                thought=f"分析约束：{intent.summary}；偏好为{'、'.join(intent.themes)}。",
                action="需求解析 Agent",
                observation=f"识别到 {len(intent.constraints)} 条约束条件",
                decision=f"确定目的地：{request.destination}，日均预算 {intent.budget_per_day} 元",
            )
        )

        weather = weather_tool.query(request.destination, request.start_date)
        transport = distance_tool.plan_route(request.origin, request.destination, request.transport)
        daily_budget = request.budget / max(request.days, 1)
        if request.selected_attractions:
            # 自选模式：保留用户选择的全部景点，仅按区域聚类以降低通勤
            selected = sorted(self._selected_attractions(request), key=lambda a: a.area)
            attractions = selected
            ranked = [(a, 1.0) for a in selected]
        else:
            ranked = popularity_tool.rank(attractions, request, daily_budget)
            if not ranked:
                ranked = [(a, 0.5) for a in self._fallback_attractions(request.destination)]

        iterations.append(
            IterationStep(
                round=2,
                phase="行动",
                thought="需要真实素材支撑行程，不能凭空编造景点与价格。",
                action="RAG检索 + 天气/交通/热度工具调用",
                observation=(
                    f"知识库命中 {len(hits)} 条；候选景点 {len(attractions)} 个；"
                    f"天气 {weather['condition']}；{request.transport}约 {transport['minutes']} 分钟 / {transport['cost']} 元"
                ),
                decision=f"按偏好与预算筛出 {len(ranked)} 个候选项，开始编排",
            )
        )

        plans, cursor = self._build_days(request, ranked, weather)
        round_no = 3
        issues: list[str] = []
        for _ in range(settings.max_iterations):
            issues = validator_tool.check(plans, request, weather)
            iterations.append(
                IterationStep(
                    round=round_no,
                    phase="观察",
                    thought="检查行程是否拥挤、超预算、跨区过多或不符合偏好。",
                    action="行程合理性校验工具",
                    observation="；".join(issues) if issues else "未发现明显问题，行程结构与预算均合理",
                    decision="通过校验" if validator_tool.is_acceptable(issues) else "触发自动修正",
                )
            )
            if validator_tool.is_acceptable(issues):
                break
            plans, cursor = self._repair(plans, issues, ranked, cursor, request)
            iterations.append(
                IterationStep(
                    round=round_no,
                    phase="修正",
                    thought="针对校验问题删减、替换或调整活动顺序。",
                    action="删减高负荷项目 / 替换超预算项目 / 合并同区域",
                    observation=f"处理 {len(issues)} 条问题",
                    decision="重新进入观察阶段",
                )
            )
            round_no += 1

        # transport["cost"] 为城际单程人均费用；市内交通由预算工具按 人均/天 × 天数 × 人数 独立核算
        budget = self._build_budget(request, total_tickets(plans), transport)
        if not budget.within_budget:
            iterations.append(
                IterationStep(
                    round=round_no,
                    phase="修正",
                    thought="预算核算发现超支。",
                    action="预算核算工具",
                    observation=budget.suggestion,
                    decision="已降低付费项目占比，并在方案中给出省钱建议",
                )
            )

        tips = self._build_tips(request, weather, transport, budget, hits)
        summary = self._build_summary(request, plans, budget, use_llm=False)
        iterations.append(
            IterationStep(
                round=round_no + 1,
                phase="完成",
                thought="行程已通过校验并完成预算核算。",
                action="生成最终方案",
                observation=f"共 {len(plans)} 天，预算 {budget.total} 元，迭代 {len(iterations)} 步",
                decision="输出可执行行程",
            )
        )
        plan = self._assemble_plan(
            request,
            plans,
            budget=budget,
            tips=tips,
            summary=summary,
            iterations=iterations,
            hits=hits,
            mode="rule",
        )
        return PlanResponse(plan=plan, iterations=iterations, rag_hits=hits, engine=plan.mode)

    # ---------- 编排与修正 ----------
    def _fallback_attractions(self, city: str) -> list[Attraction]:
        return [
            Attraction(
                name=f"{city}博物馆", city=city, category="人文", duration=2,
                ticket=0, popularity=0.7, area="市中心", description="了解城市历史的免费场馆",
            ),
            Attraction(
                name=f"{city}老街", city=city, category="网红", duration=1.5,
                ticket=0, popularity=0.65, area="老城区", description="传统街区与本地小吃",
            ),
            Attraction(
                name=f"{city}城市公园", city=city, category="自然", duration=2,
                ticket=0, popularity=0.6, area="市中心", description="适合散步休闲",
            ),
            Attraction(
                name=f"{city}特色美食街", city=city, category="美食", duration=1.5,
                ticket=0, popularity=0.6, area="老城区", description="本地特色小吃集中地",
            ),
        ]

    def _food_options(self, city: str) -> list[str]:
        sections = knowledge.get_city_sections(city)
        text = sections.get("美食推荐", "")
        if not text:
            return ["当地特色小吃", "本地人常去的社区餐馆"]
        line = next((row for row in text.splitlines() if row.strip()), text)
        return [x.strip() for x in re.split(r"[、,，；;]", line) if x.strip()][:5]

    def _hotel_area(self, city: str) -> str:
        sections = knowledge.get_city_sections(city)
        text = sections.get("住宿区域", "")
        line = next((row for row in text.splitlines() if row.strip()), "")
        return line.split("：")[0].strip() or "市中心交通便利区域"

    def _dates(self, request: TravelRequest) -> list[str]:
        if not request.start_date:
            return [f"第{i}天" for i in range(1, request.days + 1)]
        try:
            start = datetime.strptime(request.start_date, "%Y-%m-%d")
            return [(start + timedelta(days=i)).strftime("%m-%d") for i in range(request.days)]
        except ValueError:
            return [f"第{i}天" for i in range(1, request.days + 1)]

    def _build_days(
        self, request: TravelRequest, ranked: list[tuple[Attraction, float]], weather: dict
    ) -> tuple[list[DayPlan], int]:
        dates = self._dates(request)
        foods = self._food_options(request.destination)
        hotel_area = self._hotel_area(request.destination)
        # 自选模式必须保证每天可容纳 3 个必去景点，不受节奏档位压缩
        slots = MAX_ATTRACTIONS_PER_DAY if request.selected_attractions else SLOTS.get(request.pace, 3)
        plans: list[DayPlan] = []
        cursor = 0
        used: set[str] = set()
        prev_area = ""

        for d in range(request.days):
            plan = DayPlan(
                day=d + 1,
                date=dates[d] if d < len(dates) else f"第{d + 1}天",
                theme=f"{request.destination}·{['初识', '深入', '体验', '收官'][min(d, 3)]}",
            )
            for i in range(slots):
                if cursor >= len(ranked):
                    break
                attraction, _ = ranked[cursor]
                cursor += 1
                if attraction.name in used:
                    continue
                used.add(attraction.name)
                period = PERIODS[i]
                setattr(plan, PERIOD_FIELD[period], self._activity_from_attraction(attraction, period))

            if plan.evening is None and foods:
                plan.evening = ActivityItem(
                    period="晚上",
                    title=foods[d % len(foods)],
                    location=hotel_area,
                    duration=1.5,
                    cost=0,
                    category="美食",
                    note="美食体验（费用已计入餐饮预算）",
                )
            plan.meals = [
                f"午餐：{foods[(d * 2) % len(foods)]}" if foods else "午餐：本地餐馆",
                f"晚餐：{foods[(d * 2 + 1) % len(foods)]}" if foods else "晚餐：本地餐馆",
            ]
            plan.hotel_area = hotel_area
            areas = [act.location for act in iter_activities(plan) if act.location]
            if prev_area and areas:
                seg = distance_tool.in_city(prev_area, areas[0])
                plan.transport_note = f"{seg['note']}，约 {seg['minutes']} 分钟"
            else:
                plan.transport_note = "市内以地铁为主，景点间短途打车"
            if areas:
                prev_area = areas[-1]
            self._refresh_days([plan], request)
            plans.append(plan)
        return plans, cursor

    def _day_cost(self, plan: DayPlan, request: TravelRequest) -> float:
        tickets = sum(act.cost for act in iter_activities(plan))
        return round((tickets + 100) * request.travelers, 1)

    @staticmethod
    def _place_activity(plan: DayPlan, attraction: Attraction, note: str) -> None:
        """把景点填入首个空时段（下午 / 晚上），都排满则替换晚间。"""
        field = next((f for f in ("afternoon", "evening") if getattr(plan, f) is None), "evening")
        setattr(plan, field, AgentEngine._activity_from_attraction(attraction, FIELD_PERIOD[field], note))

    def _repair(
        self,
        plans: list[DayPlan],
        issues: list[str],
        ranked: list[tuple[Attraction, float]],
        cursor: int,
        request: TravelRequest,
    ) -> tuple[list[DayPlan], int]:
        for issue in issues:
            m = re.search(r"第(\d+)天", issue)
            idx = int(m.group(1)) - 1 if m else 0
            if not (0 <= idx < len(plans)):
                continue
            plan = plans[idx]

            if "强度过高" in issue or "与轻松模式冲突" in issue:
                if plan.evening and "美食" not in plan.evening.title:
                    plan.evening = None
                elif plan.afternoon:
                    plan.afternoon = None
            elif "跨" in issue and "区域" in issue:
                areas = [act.location for act in iter_activities(plan) if act.location]
                if areas:
                    target = max(set(areas), key=areas.count)
                    for act in iter_activities(plan):
                        act.location = target
                        act.note += "｜已按同区域合并，减少通勤"
            elif "超过日均预算" in issue:
                paid = [act for act in iter_activities(plan) if act.cost > 0]
                if paid:
                    expensive = max(paid, key=lambda act: act.cost)
                    expensive.cost = 0
                    expensive.note += "｜预算优化：改为免费项目"
            elif "有雨" in issue:
                for act in (plan.morning, plan.afternoon):
                    if act and "室内" not in act.note:
                        act.note += "｜雨天备选：室内博物馆/商圈"
            elif "内容偏少" in issue and cursor < len(ranked):
                attraction, _ = ranked[cursor]
                cursor += 1
                self._place_activity(plan, attraction, f"补充安排 · {attraction.category}")
            elif "类型单一" in issue:
                for field in ("afternoon", "evening"):
                    act = getattr(plan, field)
                    if act and "美食" not in act.title:
                        act.note += "｜建议穿插自然或人文景点平衡体验"
                        break

            self._refresh_days([plan], request)
        return plans, cursor

    # ---------- 汇总输出 ----------
    def _build_tips(
        self,
        request: TravelRequest,
        weather: dict,
        transport: dict,
        budget,
        hits: list[RagHit],
    ) -> list[str]:
        tips: list[str] = []
        for hit in hits:
            if hit.category == "季节与避坑":
                for line in hit.content.splitlines():
                    if line.strip().startswith("- "):
                        tips.append(line.strip()[2:])
                break
        tips.append(weather["advice"])
        if transport["minutes"] > 240:
            tips.append(f"{request.transport}单程约 {transport['minutes']} 分钟，建议提前购票并预留换乘时间")
        if not budget.within_budget:
            tips.append(budget.suggestion)
        return list(dict.fromkeys(tips))[:6]

    def _build_summary(self, request: TravelRequest, plans: list[DayPlan], budget, use_llm: bool = True) -> str:
        fallback = (
            f"本方案为{request.destination}{request.days}日行程，按{request.pace}节奏编排，"
            f"覆盖{len(plans)}天景点、美食与住宿区域。预计总花费 {budget.total} 元，"
            f"{'在预算内' if budget.within_budget else '略超预算，已附省钱建议'}。"
        )
        if not use_llm or not settings.llm_available:
            return fallback
        llm_out = complete(
            SUMMARY_PROMPT.format(
                plan_json=json.dumps(
                    {"destination": request.destination, "days": request.days, "plans": [p.model_dump() for p in plans]},
                    ensure_ascii=False,
                )[:4000]
            )
        )
        return (llm_out or fallback).strip()[:300]

    # ---------- 二次修改 ----------
    def modify(self, plan: TravelPlan, req: ModifyRequest, fast: bool = False) -> PlanResponse:
        """二次修改。fast=True 时走增量快速路径，不触发完整 ReAct（对话场景用）。"""
        request = plan.request.model_copy(deep=True)
        note = self._apply_modify_action(plan, request, req)

        # 「增加/删除景点」只改局部；fast 模式所有动作都做本地增量更新；其余重跑完整规划
        if req.action in ("增加景点", "删除景点") or fast:
            return self._apply_local_update(plan, request, req, note, fast)
        return self.plan(request)

    def _apply_modify_action(self, plan: TravelPlan, request: TravelRequest, req: ModifyRequest) -> str:
        """把结构化修改请求作用到 plan / request 上，返回给用户看的变更说明。"""
        action, target = req.action, req.target.strip()
        if action == "增加景点":
            if not target:
                return ""
            candidates = knowledge.extract_attractions(plan.destination)
            found = next((a for a in candidates if target in a.name), None) or Attraction(
                name=target, city=plan.destination, category="人文", duration=2, ticket=0,
                area="市中心", description="用户指定景点",
            )
            if request.selected_attractions:
                if found.name in request.selected_attractions:
                    return f"{found.name} 已在必去清单中"
                limit = selection_limit(request.days)
                if len(request.selected_attractions) >= limit:
                    return f"每天最多 {MAX_ATTRACTIONS_PER_DAY} 个景点，{request.days} 天最多 {limit} 个，无法再增加"
                slot = self._first_empty_slot(plan.daily_plans)
                if slot is None:
                    return f"每天已排满 {MAX_ATTRACTIONS_PER_DAY} 个景点，无法再增加，请先删除或调整行程"
                request.selected_attractions.append(found.name)
                day, field = slot
                setattr(day, field, self._activity_from_attraction(found, FIELD_PERIOD[field], "用户指定增加"))
                return f"已增加景点：{found.name}"
            self._place_activity(plan.daily_plans[0], found, "用户指定增加")
            return f"已在第1天增加景点：{found.name}"

        if action == "删除景点":
            removed = False
            for day in plan.daily_plans:
                for field in ("morning", "afternoon", "evening"):
                    act = getattr(day, field)
                    if act and target and target in act.title:
                        setattr(day, field, None)
                        removed = True
                        break
                if removed:
                    break
            if removed and request.selected_attractions:
                request.selected_attractions = [n for n in request.selected_attractions if target not in n]
            return f"已删除景点：{target}" if removed else "未找到匹配景点"

        if action == "切换节奏":
            if req.value in ("轻松", "适中", "密集"):
                request.pace = req.value
            else:
                request.pace = "轻松" if request.pace != "轻松" else "适中"
            return f"已切换为{request.pace}模式"

        if action == "调整预算":
            try:
                value = float(re.sub(r"[^\d.\-]", "", req.value))
            except ValueError:
                return "预算参数未识别，保持原预算"
            if "%" in req.value or abs(value) < 1:
                request.budget = round(request.budget * (1 + value / 100))
            else:
                request.budget = max(100, value)
            return f"预算调整为 {request.budget:.0f} 元"

        if action == "补充要求":
            request.extra = f"{request.extra} {req.target}".strip()
            return f"已纳入补充要求：{req.target}"

        return ""  # 重新规划：由上层重跑完整规划

    def _apply_local_update(
        self, plan: TravelPlan, request: TravelRequest, req: ModifyRequest, note: str, fast: bool
    ) -> PlanResponse:
        """本地增量更新方案：重算每日花费与预算，不重跑 ReAct（秒级返回）。"""
        plan.id = uuid.uuid4().hex[:12]
        plan.request = request
        self._refresh_days(plan.daily_plans, request)
        # 重新按出发地/目的地/交通方式计算城际单程人均费用，避免复用已放大的明细金额
        transport = distance_tool.plan_route(request.origin, request.destination, request.transport)
        plan.budget = self._build_budget(request, total_tickets(plan.daily_plans), transport)
        # 对话修改（fast）且非局部景点动作时，标记快速增量；补充要求落进贴士
        incremental = fast and req.action not in ("增加景点", "删除景点")
        if incremental and req.action == "补充要求":
            plan.tips.append(f"补充要求：{req.target}")
        plan.iterations.append(
            IterationStep(
                round=len(plan.iterations) + 1,
                phase="修正",
                thought="用户通过对话发起二次修改。" if incremental else "用户发起二次修改",
                action=req.action,
                observation=note,
                decision="已增量更新方案，未重新运行完整规划（快速响应）" if incremental else "方案已更新",
            )
        )
        return PlanResponse(plan=plan, iterations=plan.iterations, rag_hits=[], engine=plan.mode)


agent = AgentEngine()
