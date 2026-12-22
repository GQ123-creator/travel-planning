"""距离与交通规划工具：真实经纬度距离 + 高德路线（可选）+ 途牛票价（可选）。

数据来源优先级（「接口先降级处理」）：
1. 距离：30 城内置经纬度 → Haversine → 绕行系数（确定性，两次调用一致）
2. 路线时长：配置 AMAP_KEY 时调高德真实路线，失败回退内置估算
3. 费用：途牛真实票价命中时优先，否则按距离估算
"""

from __future__ import annotations

import math
import zlib

from app.config import settings
from app.rag import market_data

# 30 城中心经纬度（lat, lng）——用于确定性距离计算
CITY_COORDS: dict[str, tuple[float, float]] = {
    "上海": (31.23, 121.47), "苏州": (31.30, 120.58), "杭州": (30.27, 120.16),
    "南京": (32.06, 118.80), "北京": (39.90, 116.40), "西安": (34.34, 108.94),
    "成都": (30.66, 104.06), "重庆": (29.56, 106.55), "武汉": (30.59, 114.30),
    "厦门": (24.48, 118.09), "青岛": (36.07, 120.38), "长沙": (28.23, 112.94),
    "广州": (23.13, 113.26), "深圳": (22.54, 114.06), "天津": (39.08, 117.20),
    "昆明": (25.04, 102.72), "大理": (25.60, 100.27), "丽江": (26.87, 100.23),
    "洛阳": (34.62, 112.45), "黄山": (29.72, 118.34), "桂林": (25.27, 110.29),
    "三亚": (18.25, 109.51), "哈尔滨": (45.80, 126.53), "张家界": (29.13, 110.48),
    "九寨沟": (33.26, 103.92), "敦煌": (40.14, 94.66), "拉萨": (29.65, 91.13),
    "贵阳": (26.65, 106.63), "扬州": (32.39, 119.42), "泉州": (24.87, 118.68),
}

# 交通方式 → (绕行系数, 巡航速度km/h, 固定耗时分钟)
MODE_PROFILE = {
    "飞机": (1.06, 720, 90),
    "高铁": (1.28, 250, 40),
    "自驾": (1.32, 75, 0),
    "不限": (1.28, 250, 40),
}

AMAP_ENDPOINT = {
    "自驾": "https://restapi.amap.com/v3/direction/driving",
    "飞机": "https://restapi.amap.com/v3/direction/driving",  # 无飞行路线接口，回退估算
    "高铁": "https://restapi.amap.com/v3/direction/transit/integrated",
    "不限": "https://restapi.amap.com/v3/direction/driving",
}


class DistanceTool:
    name = "distance_plan"
    description = "估算两地距离、交通时长与费用，支持高铁/飞机/自驾/市内交通"

    def intercity(self, origin: str, destination: str, mode: str = "高铁") -> dict:
        km = self._city_distance(origin, destination)
        if km == 0:
            return {
                "distance_km": 0, "minutes": 0, "cost": 0, "mode": mode,
                "source": "same_city", "price_source": "none",
            }
        factor, speed, fixed = MODE_PROFILE.get(mode, MODE_PROFILE["不限"])
        route_km = round(km * factor, 1)
        minutes = int(fixed + route_km / speed * 60)
        estimate_cost = self._estimate_cost(route_km, mode)

        # 途牛真实票价优先（仅上海出发且命中时，避免张冠李戴）
        real_price = market_data.get_transport_price(destination, mode, origin=origin)
        if real_price is not None:
            return {
                "distance_km": route_km, "minutes": minutes, "cost": real_price,
                "mode": mode, "source": "tuniu", "price_source": "tuniu",
                "estimate_cost": estimate_cost,
            }
        return {
            "distance_km": route_km, "minutes": minutes, "cost": estimate_cost,
            "mode": mode, "source": "estimate", "price_source": "estimate",
        }

    def _estimate_cost(self, route_km: float, mode: str) -> int:
        if mode == "飞机":
            return round(380 + route_km * 0.35)
        if mode == "自驾":
            return round(route_km * 0.55 + route_km * 0.45)  # 油费 + 过路费
        return round(route_km * 0.46)  # 高铁

    def in_city(self, area_a: str, area_b: str) -> dict:
        """市内跨区通勤估算。区域名做稳定哈希（同输入恒等），无随机数。"""
        if not area_a or not area_b or area_a == area_b:
            return {"distance_km": 1.5, "minutes": 12, "cost": 8, "note": "同区域步行或短途打车"}
        seed = zlib.crc32(f"{area_a}|{area_b}".encode())
        km = round(3 + (seed % 120) / 10, 1)  # 3~15km，确定性
        minutes = int(km * 4 + 10)
        return {
            "distance_km": km,
            "minutes": minutes,
            "cost": round(12 + km * 2.2),
            "note": "地铁/打车组合，已预留换乘时间",
        }

    def _city_distance(self, a: str, b: str) -> float:
        """两城直线距离（km），基于真实经纬度 Haversine，结果确定且物理合理。"""
        a = a.replace("市", "").strip()
        b = b.replace("市", "").strip()
        if a == b or not a or not b:
            return 0.0
        ca = CITY_COORDS.get(a)
        cb = CITY_COORDS.get(b)
        if ca and cb:
            return self._haversine(ca, cb)
        # 未知城市：仍用稳定哈希，但不影响 30 城主流程
        return 300 + zlib.crc32(f"{a}{b}".encode()) % 1200

    @staticmethod
    def _haversine(p1: tuple[float, float], p2: tuple[float, float]) -> float:
        lat1, lon1 = math.radians(p1[0]), math.radians(p1[1])
        lat2, lon2 = math.radians(p2[0]), math.radians(p2[1])
        dlat, dlon = lat2 - lat1, lon2 - lon1
        h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        return round(6371.0 * 2 * math.asin(math.sqrt(h)), 1)

    def plan_route(self, origin: str, destination: str, mode: str = "高铁") -> dict:
        """高德 Key 存在时取真实路线时长/距离，失败自动回退估算。

        费用始终走途牛真实票价或距离估算——高德路线不返回票价，不能用 0 元充数。
        """
        estimate = self.intercity(origin, destination, mode)
        if not settings.amap_key or estimate["distance_km"] == 0 or mode == "飞机":
            return estimate
        try:
            import httpx

            endpoint = AMAP_ENDPOINT.get(mode, AMAP_ENDPOINT["自驾"])
            ca = CITY_COORDS.get(origin.replace("市", ""), (31.23, 121.47))
            cb = CITY_COORDS.get(destination.replace("市", ""), (31.23, 121.47))
            params = {
                "origin": f"{ca[1]},{ca[0]}",
                "destination": f"{cb[1]},{cb[0]}",
                "key": settings.amap_key,
            }
            if "transit" in endpoint:
                params["city"] = destination.replace("市", "")
            resp = httpx.get(endpoint, params=params, timeout=6)
            if resp.status_code == 200 and resp.json().get("status") == "1":
                data = resp.json()
                path = (
                    data["route"]["paths"][0]
                    if "route" in data and data["route"].get("paths")
                    else data.get("transits", [{}])[0]
                )
                distance_km = round(int(path.get("distance", 0)) / 1000, 1)
                minutes = int(int(path.get("duration", 0)) / 60)
                if distance_km > 0 and minutes > 0:
                    # 距离/时长用高德，费用沿用估算或途牛真实价
                    return {
                        **estimate,
                        "distance_km": distance_km,
                        "minutes": minutes,
                        "source": "amap",
                        "route_source": "amap",
                    }
        except Exception:
            pass
        return estimate


distance_tool = DistanceTool()
