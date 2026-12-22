"""天气查询工具：有 API Key 走真实服务，否则用可复现的模拟数据。"""

from __future__ import annotations

import zlib
from datetime import datetime

from app.config import settings

CONDITIONS = ["晴", "多云", "晴", "小雨", "阴", "中雨", "晴", "多云", "阵雨", "晴"]


class WeatherTool:
    name = "weather_query"
    description = "查询目的地在出行日期的天气，返回温度、降雨与游玩建议"

    def query(self, city: str, date: str = "") -> dict:
        if settings.weather_api_key and date:
            real = self._query_openweather(city, date)
            if real:
                return real
        return self._mock(city, date)

    def _mock(self, city: str, date: str) -> dict:
        seed = zlib.crc32(f"{city}|{date}".encode())
        condition = CONDITIONS[seed % len(CONDITIONS)]
        month = int(date[5:7]) if len(date) >= 7 and date[5:7].isdigit() else datetime.now().month
        if month in (6, 7, 8):
            low, high = 24, 35
        elif month in (12, 1, 2):
            low, high = -5, 10
        else:
            low, high = 10, 26
        high -= seed % 3
        rainy = "雨" in condition
        advice = (
            "雨天优先安排博物馆、商圈等室内项目，户外景点顺延"
            if rainy
            else "天气适合户外游览，注意防晒补水"
        )
        return {
            "city": city,
            "date": date,
            "condition": condition,
            "low": low,
            "high": high,
            "rainy": rainy,
            "advice": advice,
            "source": "mock",
        }

    def _query_openweather(self, city: str, date: str) -> dict | None:
        """预留真实接口：配置 WEATHER_API_KEY 后生效，失败自动回退 Mock。"""
        try:
            import httpx

            resp = httpx.get(
                "https://api.openweathermap.org/data/2.5/weather",
                params={"q": city, "appid": settings.weather_api_key, "units": "metric", "lang": "zh_cn"},
                timeout=6,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            condition = data["weather"][0]["description"]
            rainy = "雨" in condition
            return {
                "city": city,
                "date": date,
                "condition": condition,
                "low": int(data["main"]["temp_min"]),
                "high": int(data["main"]["temp_max"]),
                "rainy": rainy,
                "advice": "雨天优先室内项目" if rainy else "天气适合户外游览",
                "source": "openweathermap",
            }
        except Exception:
            return None


weather_tool = WeatherTool()
