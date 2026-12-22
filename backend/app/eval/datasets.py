"""内置评测集：覆盖不同城市/天数/预算/偏好/节奏/出行方式，含边界用例。

每条 case 用 dict 描述，字段与 TravelRequest 一致。测试集刻意包含：
- 热门城市（成都、杭州、北京…）与新增城市（哈尔滨、泉州…）
- 轻松/适中/密集三种节奏
- 单人/多人、高铁/飞机/自驾
- 带 avoid 的避坑用例
- 预算偏低/偏高的边界用例
- 不指定目的地（考验系统自主推荐）的用例
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from app.models import TravelRequest


@dataclass
class EvalCase:
    """一个评测用例。"""

    id: str
    name: str
    request: dict
    category: str = "常规"
    expectation: str = ""


CASES: list[EvalCase] = [
    EvalCase("c01", "成都美食人文3日", {"destination": "成都", "origin": "上海", "days": 3, "budget": 4000, "transport": "高铁", "preferences": ["美食", "人文"], "pace": "适中"}, "常规", "美食人文类活动为主"),
    EvalCase("c02", "杭州轻松周末2日", {"destination": "杭州", "origin": "上海", "days": 2, "budget": 2500, "transport": "高铁", "preferences": ["自然", "美食"], "pace": "轻松"}, "常规", "低负荷、自然类为主"),
    EvalCase("c03", "北京人文密集4日", {"destination": "北京", "origin": "广州", "days": 4, "budget": 6000, "transport": "飞机", "preferences": ["人文", "历史"], "pace": "密集"}, "常规", "高密度、历史文化为主"),
    EvalCase("c04", "厦门自然休闲3日", {"destination": "厦门", "origin": "北京", "days": 3, "budget": 3500, "transport": "飞机", "preferences": ["自然", "网红"], "pace": "适中"}, "常规"),
    EvalCase("c05", "重庆网红美食3日", {"destination": "重庆", "origin": "成都", "days": 3, "budget": 3000, "transport": "高铁", "preferences": ["网红", "美食"], "pace": "密集"}, "常规"),
    EvalCase("c06", "西安亲子人文3日", {"destination": "西安", "origin": "上海", "days": 3, "budget": 5000, "travelers": 3, "transport": "飞机", "preferences": ["人文", "亲子"], "pace": "适中"}, "多人", "3人同行预算核算正确"),
    EvalCase("c07", "哈尔滨冬季避坑2日", {"destination": "哈尔滨", "origin": "上海", "days": 2, "budget": 3000, "transport": "飞机", "preferences": ["人文", "美食"], "pace": "适中", "avoid": ["中央大街"]}, "避坑", "避开项不出现"),
    EvalCase("c08", "泉州人文2日", {"destination": "泉州", "origin": "厦门", "days": 2, "budget": 2000, "transport": "高铁", "preferences": ["人文"], "pace": "轻松"}, "新增城市"),
    EvalCase("c09", "张家界自然徒步3日", {"destination": "张家界", "origin": "长沙", "days": 3, "budget": 4500, "transport": "高铁", "preferences": ["自然", "徒步"], "pace": "密集"}, "新增城市"),
    EvalCase("c10", "自驾苏州轻松2日", {"destination": "苏州", "origin": "上海", "days": 2, "budget": 2200, "transport": "自驾", "preferences": ["人文", "轻松"], "pace": "轻松"}, "常规"),
    EvalCase("c11", "低预算昆明2日", {"destination": "昆明", "origin": "广州", "days": 2, "budget": 800, "transport": "高铁", "preferences": ["自然"], "pace": "轻松"}, "边界", "低预算下给出省钱建议"),
    EvalCase("c12", "高预算三亚5日", {"destination": "三亚", "origin": "北京", "days": 5, "budget": 15000, "travelers": 2, "transport": "飞机", "preferences": ["自然", "亲子"], "pace": "适中"}, "边界", "高预算人均日均合理"),
    EvalCase("c13", "自主推荐目的地3日", {"destination": "", "origin": "上海", "days": 3, "budget": 4000, "preferences": ["美食"], "pace": "适中"}, "边界", "未指定目的地时系统自主推荐"),
    EvalCase("c14", "单人青岛美食3日", {"destination": "青岛", "origin": "北京", "days": 3, "budget": 2800, "travelers": 1, "transport": "高铁", "preferences": ["美食", "自然"], "pace": "适中"}, "常规"),
]


def list_cases() -> list[dict]:
    """返回用例列表（可序列化）。"""
    return [asdict(c) for c in CASES]


def get_case(case_id: str) -> EvalCase | None:
    return next((c for c in CASES if c.id == case_id), None)


def build_request(case: EvalCase) -> TravelRequest:
    """把用例 dict 转成强类型请求，缺省字段用 TravelRequest 默认值补齐。"""
    return TravelRequest.model_validate(case.request)
