"""行程合理性校验工具：检查时间、体力、预算、换乘与天气匹配度。"""

from __future__ import annotations

from app.models import DayPlan, TravelRequest, day_load_score, iter_activities


class ValidatorTool:
    name = "itinerary_validate"
    description = "校验每日行程是否拥挤、超预算、跨区过多或不符合偏好"

    def check(self, plans: list[DayPlan], request: TravelRequest, weather: dict | None = None) -> list[str]:
        if request.selected_attractions:
            # 自选景点模式以必去清单为硬约束：由编排器保证全覆盖与每天≤3，不做删减/替换类修正
            return []
        issues: list[str] = []
        per_day_budget = request.budget / max(request.days, 1)

        for plan in plans:
            activities = iter_activities(plan)
            total_hours = sum(a.duration for a in activities)
            plan.load_score = day_load_score(plan)

            if total_hours > 9:
                issues.append(f"第{plan.day}天安排 {total_hours:.1f} 小时，强度过高，建议删减一个景点")
            if len(activities) < 2 and request.pace != "轻松":
                issues.append(f"第{plan.day}天内容偏少，可补充一个就近景点")
            if request.pace == "轻松" and len(activities) > 2:
                issues.append(f"第{plan.day}天与轻松模式冲突，建议去掉晚间项目")
            if plan.estimated_cost > per_day_budget * 1.25:
                issues.append(f"第{plan.day}天花费 {plan.estimated_cost:.0f} 元，超过日均预算")
            areas = {a.location for a in activities if a.location}
            if len(areas) >= 3:
                issues.append(f"第{plan.day}天跨 {len(areas)} 个区域，通勤过多，建议同日集中片区")
            if (
                weather
                and weather.get("rainy")
                and any(a.period in ("上午", "下午") for a in activities)
                and all("室内" not in a.note and "博物馆" not in a.title for a in activities)
            ):
                issues.append(f"第{plan.day}天有雨但全为户外项目，建议替换为室内场馆")

        categories = [a.category for p in plans for a in (p.morning, p.afternoon) if a]
        if categories and len(set(categories)) == 1 and len(categories) >= 4:
            issues.append("行程类型单一，建议增加自然或人文景点平衡体验")
        return issues

    def is_acceptable(self, issues: list[str]) -> bool:
        """严重问题 >=2 条时触发修正迭代。"""
        return len(issues) <= 1


validator_tool = ValidatorTool()
