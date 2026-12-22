"""景点热度筛选工具：按偏好、预算、时长对候选景点打分排序。"""

from __future__ import annotations

from app.models import Attraction, TravelRequest

PREFERENCE_MAP = {
    "人文": ["人文", "历史", "园林", "古迹", "博物馆"],
    "自然": ["自然", "湿地", "山", "湖", "海滨"],
    "网红": ["网红", "打卡", "夜游"],
    "轻松": ["美食", "人文", "街区"],
    "徒步": ["徒步", "登山", "自然"],
    "亲子": ["亲子", "动物", "乐园"],
    "美食": ["美食", "小吃", "街区"],
}


class PopularityTool:
    name = "attraction_filter"
    description = "根据偏好、预算和可用时长筛选并排序景点"

    def score(self, attraction: Attraction, request: TravelRequest, daily_budget: float) -> float:
        score = attraction.popularity * 0.35
        liked = set()
        for pref in request.preferences:
            liked.update(PREFERENCE_MAP.get(pref, [pref]))
        if any(tag in liked for tag in attraction.tags) or attraction.category in liked:
            score += 0.4
        if attraction.ticket == 0:
            score += 0.12
        elif attraction.ticket > daily_budget * 0.25:
            score -= 0.25
        if attraction.duration > 5:
            score -= 0.15
        if request.pace == "轻松" and attraction.duration > 3:
            score -= 0.2
        if request.pace == "密集" and attraction.duration <= 2:
            score += 0.1
        for avoid in request.avoid:
            if avoid and avoid in attraction.name:
                score -= 2.0
        return round(score, 3)

    def rank(
        self, attractions: list[Attraction], request: TravelRequest, daily_budget: float, top_n: int = 20
    ) -> list[tuple[Attraction, float]]:
        scored = [(a, self.score(a, request, daily_budget)) for a in attractions]
        scored.sort(key=lambda x: x[1], reverse=True)
        return [item for item in scored if item[1] > 0][:top_n]


popularity_tool = PopularityTool()
