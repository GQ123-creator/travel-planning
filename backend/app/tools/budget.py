"""预算核算工具：按人数、天数、住宿档位核算总费用并给出优化建议。

交通费用口径：
- 城际往返交通 = 出发地↔目的地单程人均费用 × 2（往返）× 人数，所有交通方式统一；
- 市内交通 = 人均每天费用 × 出行天数 × 人数，独立成项，不再混入城际交通或机动预留。

阶段4：transport_cost 可来自途牛真实票价（transport_source=tuniu），
住宿可用真实价格区间覆盖；每个条目带 data_source 标注来源。
"""

from __future__ import annotations

from app.models import BudgetBreakdown, BudgetItem, TravelRequest

HOTEL_RATE = {"经济型": 180, "舒适型": 320, "高档型": 650, "豪华型": 1100}
MEAL_RATE = {"经济": 60, "当地特色": 100, "精致": 180}
IN_CITY_DAILY_PER_PERSON = 6.0  # 市内交通人均每天预估（元）


class BudgetTool:
    name = "budget_calculate"
    description = "核算城际往返、市内交通、住宿、门票、餐饮费用，判断是否超预算并给出调整建议"

    def calculate(
        self,
        request: TravelRequest,
        ticket_total: float,
        transport_cost: float,
        in_city_daily: float = IN_CITY_DAILY_PER_PERSON,
        transport_source: str = "estimate",
        hotel_rate_override: float | None = None,
        data_updated_at: str = "",
    ) -> BudgetBreakdown:
        """核算预算。

        Args:
            request: 出行需求（人数、天数、交通方式、出发地、目的地等）。
            ticket_total: 行程中单人门票合计。
            transport_cost: 出发地↔目的地的城际单程人均费用。
            in_city_daily: 市内交通人均每天费用，默认 6 元。
            transport_source: 城际费用来源 tuniu/estimate，用于明细标注。
            hotel_rate_override: 真实酒店均价（元/晚），命中时覆盖偏好估算价。
            data_updated_at: 真实数据采集时点，写入 note 供前端展示。
        """
        nights = max(request.days - 1, 1)
        hotel_rate = hotel_rate_override if hotel_rate_override else HOTEL_RATE.get(request.accommodation, 320)
        hotel_source = "tuniu" if hotel_rate_override else "estimate"
        meal_rate = MEAL_RATE.get(request.dining, 100)
        people = request.travelers
        days = request.days

        # 城际往返：单程 × 2（去程+回程）× 人数，所有交通方式统一口径
        one_way = round(transport_cost, 2)
        intercity = round(one_way * 2 * people)
        # 市内交通：人均每天 × 天数 × 人数，独立核算
        in_city = round(in_city_daily * days * people)

        hotel = round(hotel_rate * nights * max(1, (people + 1) // 2))
        meals = round(meal_rate * days * people)
        tickets = round(ticket_total * people)
        # 机动预留仅作应急，不再包含市内交通
        misc = round(request.budget * 0.06)

        asof = f" · 数据{data_updated_at}" if data_updated_at and transport_source == "tuniu" else ""
        source_label = "途牛实时票价" if transport_source == "tuniu" else "距离估算"
        items = [
            BudgetItem(
                category="城际往返交通",
                amount=intercity,
                note=f"{request.origin}↔{request.destination} {request.transport} · 单程{one_way:.0f}元 × 2程 × {people}人（{source_label}{asof}）",
                data_source=transport_source,
            ),
            BudgetItem(
                category="市内交通",
                amount=in_city,
                note=f"{in_city_daily:.0f}元/人/天 × {days}天 × {people}人",
                data_source="estimate",
            ),
            BudgetItem(
                category="住宿",
                amount=hotel,
                note=f"{request.accommodation} · {nights}晚" + ("（途牛实时均价）" if hotel_source == "tuniu" else ""),
                data_source=hotel_source,
            ),
            BudgetItem(category="门票", amount=tickets, note=f"{people}人合计", data_source="estimate"),
            BudgetItem(category="餐饮", amount=meals, note=f"{request.dining} · {days}天", data_source="estimate"),
            BudgetItem(
                category="机动预留",
                amount=misc,
                note="应急/临时购物，不重复计入市内交通",
                data_source="estimate",
            ),
        ]
        total = round(sum(i.amount for i in items))
        within = total <= request.budget
        if within:
            gap = request.budget - total
            suggestion = f"预算内，剩余约 {gap} 元可作为机动资金或升级住宿。"
        else:
            over = total - request.budget
            suggestion = (
                f"超出预算约 {over} 元。建议：将住宿降一档、减少1个付费景点、"
                f"或把部分打车改为地铁，预计可节省 {int(over * 1.2)} 元。"
            )
        return BudgetBreakdown(
            items=items,
            total=total,
            budget=request.budget,
            within_budget=within,
            suggestion=suggestion,
        )


budget_tool = BudgetTool()
