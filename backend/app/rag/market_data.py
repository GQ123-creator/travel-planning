"""途牛真实价格读取：从采集数据为规划与预算提供可查证的价格。

数据来源：data/tuniu/city_data.json（由 scripts/collect_tuniu.py 采集）。
设计原则：
1. 只读本地 JSON，不发网络请求，规划时零延迟。
2. 任何异常都返回 None / 默认值，绝不抛异常中断规划（「接口先降级处理」）。
3. 门票数据当前因上游 429 限流未回填，全部返回 None → 自动用知识库静态价；
   交通票价与酒店价真实可用，命中时优先采用。
"""

from __future__ import annotations

import json
from functools import lru_cache

from app.config import BASE_DIR

DATA_PATH = BASE_DIR / "data" / "tuniu" / "city_data.json"


@lru_cache(maxsize=1)
def _load() -> dict:
    try:
        if DATA_PATH.exists():
            return json.loads(DATA_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[MarketData] 读取失败，全部降级为估算：{exc}")
    return {}


def reload() -> None:
    """采集脚本更新数据后手动刷新缓存。"""
    _load.cache_clear()


def _city_data(city: str) -> dict:
    if not city:
        return {}
    data = _load()
    return data.get(city, data.get(city.replace("市", ""), {})) or {}


def get_transport_price(city: str, mode: str, origin: str = "") -> float | None:
    """返回目的地的单程人均真实票价（元），未命中返回 None。

    采集源固定为「上海出发」，因此只有用户也从上海出发时才能采用，
    避免把「上海→成都」的票价误用在「北京→成都」上（后者会降级为距离估算）。
    """
    info = _city_data(city).get("transport", {}) or {}
    data_origin = info.get("origin", "")
    # 双向校验：数据记录的出发地 & 用户实际出发地都必须是上海
    if data_origin and data_origin not in ("上海", "上海市"):
        return None
    if origin and origin.replace("市", "") not in ("上海", ""):
        return None
    if mode == "飞机" and info.get("flight_low"):
        return float(info["flight_low"])
    if mode == "高铁" and info.get("train_low"):
        return float(info["train_low"])
    # 自驾无真实票价，交给距离工具估算
    return None


def get_hotel_range(city: str) -> dict:
    """返回城市酒店价格区间与代表酒店，未命中返回空 dict。"""
    info = _city_data(city).get("hotel", {}) or {}
    return {
        "low": float(info.get("low", 0)) or None,
        "high": float(info.get("high", 0)) or None,
        "areas": info.get("areas", []),
        "representatives": info.get("representatives", []),
    }


def get_attraction_price(city: str, name: str) -> float | None:
    """按景点名精确匹配门票起价，未命中返回 None（上游 429 时全为空）。

    沿用采集脚本的严格匹配：过滤套餐/游船/讲解等非纯门票条目。
    """
    ticket = _city_data(city).get("ticket", {}) or {}
    if not ticket:
        return None
    # 精确匹配，其次允许「名字包含在 key 中」的有限宽松匹配
    if name in ticket:
        return _pick_price(ticket[name])
    for key, item in ticket.items():
        if name and (name in key or key in name) and len(name) >= 3:
            price = _pick_price(item)
            if price is not None:
                return price
    return None


def _pick_price(item) -> float | None:
    if isinstance(item, (int, float)):
        return float(item) if item > 0 else None
    if isinstance(item, dict):
        price = item.get("price", 0)
        try:
            price = float(price)
        except (TypeError, ValueError):
            return None
        return price if 0 < price < 2000 else None
    return None


def data_freshness() -> str:
    """返回数据采集时点，供前端标注「数据时点」。"""
    cities = _load()
    dates = [v.get("updated_at", "") for v in cities.values() if v.get("updated_at")]
    if not dates:
        return ""
    return max(dates)


def coverage() -> dict:
    """返回各类数据的覆盖情况，供配置页/文档展示。"""
    cities = _load()
    with_transport = sum(1 for v in cities.values() if (v.get("transport") or {}).get("flight_low") or (v.get("transport") or {}).get("train_low"))
    with_hotel = sum(1 for v in cities.values() if (v.get("hotel") or {}).get("low"))
    with_ticket = sum(1 for v in cities.values() if v.get("ticket"))
    return {
        "total": len(cities),
        "transport": with_transport,
        "hotel": with_hotel,
        "ticket": with_ticket,
        "updated_at": data_freshness(),
    }
