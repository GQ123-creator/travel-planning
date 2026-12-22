"""途牛旅行数据采集脚本。

用途：批量采集各城市的门票、酒店、线路、交通真实数据，输出结构化 JSON，
供 RAG 知识库引用。数据为实时价格/库存，建议定期重跑刷新。

用法：
    python scripts/collect_tuniu.py                    # 采集全部城市
    python scripts/collect_tuniu.py --cities 成都 杭州  # 指定城市
    python scripts/collect_tuniu.py --only ticket       # 只采集某类
    python scripts/collect_tuniu.py --refresh           # 忽略缓存强制刷新

依赖：系统已安装 tuniu-cli 且已完成 OAuth 授权（source=workbuddy）。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "tuniu"
CACHE_FILE = DATA_DIR / "cache.json"
OUTPUT_FILE = DATA_DIR / "city_data.json"
SOURCE = "workbuddy"

# Windows 下 npm 的 tuniu 入口是 .cmd 批处理，需完整路径 + shell=True 才能被 subprocess 找到
import os as _os
TUNIU_BIN = _os.environ.get(
    "TUNIU_BIN",
    "C:/Users/gengg/.workbuddy/binaries/node/cli-connector-packages/tuniu.cmd",
)

# 出发地（交通票价参考基准）
ORIGIN = "上海"

# 各城市的核心景点（用于门票查询，与知识文档保持一致）
CITY_SCENICS: dict[str, list[str]] = {
    "成都": ["大熊猫繁育研究基地", "武侯祠", "杜甫草堂", "都江堰景区", "青城山"],
    "杭州": ["灵隐寺", "西湖", "西溪湿地", "宋城", "千岛湖"],
    "西安": ["秦始皇帝陵博物院", "兵马俑", "华清宫", "大雁塔", "西安城墙"],
    "苏州": ["拙政园", "苏州博物馆", "虎丘", "留园", "周庄"],
    "北京": ["故宫博物院", "八达岭长城", "颐和园", "天坛", "圆明园"],
    "上海": ["东方明珠", "上海迪士尼乐园", "豫园", "上海科技馆", "朱家角"],
    "厦门": ["鼓浪屿", "厦门大学", "南普陀寺", "环岛路", "曾厝垵"],
    "重庆": ["洪崖洞", "磁器口古镇", "武隆喀斯特", "大足石刻", "长江索道"],
    "南京": ["中山陵", "夫子庙秦淮河", "南京博物院", "明孝陵", "总统府"],
    "武汉": ["黄鹤楼", "东湖", "湖北省博物馆", "武汉大学", "木兰草原"],
    "广州": ["广州塔", "长隆旅游度假区", "陈家祠", "沙面", "白云山"],
    "深圳": ["世界之窗", "欢乐港湾", "深圳湾公园", "大梅沙", "锦绣中华"],
    "长沙": ["橘子洲", "岳麓山", "湖南博物院", "张家界国家森林公园", "世界之窗"],
    "青岛": ["栈桥", "八大关", "崂山", "青岛啤酒博物馆", "金沙滩"],
    "昆明": ["石林风景区", "滇池", "西山", "云南民族村", "九乡"],
    "大理": ["大理古城", "洱海", "崇圣寺三塔", "喜洲古镇", "苍山"],
    "丽江": ["丽江古城", "玉龙雪山", "束河古镇", "蓝月谷", "拉市海"],
    "洛阳": ["龙门石窟", "白马寺", "洛阳博物馆", "老君山", "隋唐洛阳城"],
    "天津": ["五大道", "意式风情区", "古文化街", "天津之眼", "盘山"],
    "黄山": ["黄山风景区", "宏村", "西递", "屯溪老街", "徽州古城"],
    "桂林": ["漓江", "象鼻山", "阳朔西街", "龙脊梯田", "两江四湖"],
    "三亚": ["亚龙湾", "天涯海角", "南山文化旅游区", "蜈支洲岛", "大小洞天"],
    "哈尔滨": ["冰雪大世界", "中央大街", "圣索菲亚教堂", "太阳岛", "亚布力滑雪场"],
    "张家界": ["张家界国家森林公园", "天门山", "黄龙洞", "宝峰湖", "大峡谷玻璃桥"],
    "九寨沟": ["九寨沟风景区", "黄龙风景区", "五花海", "诺日朗瀑布", "九寨千古情"],
    "敦煌": ["莫高窟", "鸣沙山月牙泉", "敦煌博物馆", "雅丹国家地质公园", "阳关"],
    "拉萨": ["布达拉宫", "大昭寺", "八廓街", "纳木错", "哲蚌寺"],
    "贵阳": ["黄果树瀑布", "青岩古镇", "黔灵山公园", "天河潭", "西江千户苗寨"],
    "扬州": ["瘦西湖", "个园", "何园", "大明寺", "东关街"],
    "泉州": ["开元寺", "清源山", "西街", "崇武古城", "洛阳桥"],
}

# 所有城市（用于酒店/线路/交通采集）
ALL_CITIES = list(CITY_SCENICS.keys())


def _now_date() -> date:
    return date.today()


def _future(days: int) -> str:
    return (_now_date() + timedelta(days=days)).isoformat()


def call_tuniu(server: str, tool: str, args: dict, timeout: int = 45,
               retries: int = 2) -> dict | None:
    """调用 tuniu CLI 并返回解析后的结构化结果，失败返回 None（带重试）。"""
    # 用列表 + shell=True：Windows 下 subprocess 会正确引用各参数，.cmd 入口也能被找到
    cmd = [TUNIU_BIN, "call", server, tool, "--source", SOURCE,
           "-a", json.dumps(args, ensure_ascii=False)]
    for attempt in range(retries + 1):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  timeout=timeout, shell=True)
            if proc.returncode != 0:
                continue
            payload = json.loads(proc.stdout)
            if not payload.get("success"):
                continue
            sc = payload.get("result", {}).get("structuredContent", {}).get("result")
            if sc:
                return json.loads(sc)
            content = payload.get("result", {}).get("content", [])
            if content and isinstance(content[0], dict):
                text = content[0].get("text", "")
                if text:
                    return json.loads(text)
        except Exception:
            pass
        if attempt < retries:
            time.sleep(1 + attempt)  # 退避
    return None


def load_cache() -> dict:
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_cache(cache: dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def collect_tickets(city: str) -> dict:
    """采集城市核心景点门票起价。返回 {景点名: {price, count, sample}}。"""
    result = {}
    for scenic in CITY_SCENICS.get(city, []):
        data = call_tuniu("ticket", "query_cheapest_tickets", {"scenic_name": scenic})
        if not data:
            continue
        tickets = data.get("tickets", [])
        if not tickets:
            continue
        # 严格过滤：scenicName 必须与目标景点高度一致，避免"成都博物馆"混入"杜甫草堂"
        key = scenic.replace("景区", "").replace("风景区", "").strip()
        # 常见别名归一
        aliases = {
            "秦始皇帝陵博物院": ["兵马俑", "秦始皇帝陵"],
            "大熊猫繁育研究基地": ["熊猫基地", "大熊猫繁育"],
            "东方明珠": ["东方明珠"],
        }
        keys = aliases.get(scenic, [key])

        def is_same_scenic(name: str) -> bool:
            if not name:
                return False
            for k in keys:
                if k and (k in name or name in k):
                    return True
            return False

        # 第一轮：优先纯门票（resName 含"门票"且不含附加项）
        exclude = ["讲解", "导览", "套餐", "组合", "体验", "代预约", "深度", "游船", "科考", "夜游", "演出", "旅拍"]
        pure, fallback = [], []
        for t in tickets:
            name = t.get("scenicName", "")
            resname = t.get("resName", "")
            if not is_same_scenic(name):
                continue
            # 排除明显属于其他景点的票型
            if any(x in resname for x in ["博物馆", "游船票", "索道", "观光车", "演出"]):
                continue
            try:
                price = float(t.get("startPrice", 0))
            except (ValueError, TypeError):
                continue
            if not (0 < price < 2000):
                continue
            item = (price, resname, t.get("departsDate", ""))
            if any(x in resname for x in exclude):
                fallback.append(item)
            elif "门票" in resname or "票" in resname:
                pure.append(item)
        matched = pure or fallback
        if matched:
            matched.sort(key=lambda x: x[0])
            result[scenic] = {
                "price": matched[0][0],
                "count": len(matched),
                "sample": matched[0][1][:40],
                "date": matched[0][2],
            }
    return result


def collect_hotels(city: str) -> dict:
    """采集城市酒店参考（价格区间、商圈、代表酒店）。"""
    check_in, check_out = _future(10), _future(11)
    data = call_tuniu("hotel", "tuniuHotelSearch", {
        "cityName": city, "checkIn": check_in, "checkOut": check_out,
    })
    if not data:
        return {}
    hotels = data.get("hotels", [])
    if not hotels:
        return {}
    prices = []
    areas = []
    reps = []
    for h in hotels:
        try:
            p = float(h.get("lowestPrice", 0))
        except (ValueError, TypeError):
            p = 0
        if p > 0:
            prices.append(p)
        area = h.get("business", "")
        if area and area not in areas:
            areas.append(area)
        if len(reps) < 4 and h.get("hotelName"):
            reps.append({
                "name": h["hotelName"],
                "star": h.get("starName", ""),
                "area": area,
                "price": p,
                "score": h.get("commentScore", ""),
            })
    return {
        "low": min(prices) if prices else 0,
        "high": max(prices) if prices else 0,
        "areas": areas[:6],
        "representatives": reps,
        "check_in": check_in,
    }


def collect_holidays(city: str) -> list[dict]:
    """采集城市度假线路参考（产品名、天数、价格）。"""
    data = call_tuniu("holiday", "searchHolidayList", {
        "keyWord": city,
        "departsDateBegin": _future(8),
        "departsDateEnd": _future(25),
    })
    if not data:
        return []
    rows = data.get("data", {}).get("rows", [])
    result = []
    seen = set()
    for r in rows:
        name = r.get("productName", "")
        if not name or name in seen:
            continue
        seen.add(name)
        try:
            price = float(r.get("price", 0))
        except (ValueError, TypeError):
            price = 0
        # 清理 HTML 标签与尖括号内容，保留可读性
        clean = name.replace("<", "【").replace(">", "】")
        result.append({
            "name": clean[:90],
            "days": r.get("tourDay", 0),
            "price": price,
        })
        if len(result) >= 4:
            break
    return result


def collect_transport(city: str) -> dict:
    """采集从 ORIGIN 到该城市的机票/火车票最低价参考。"""
    day = _future(12)
    out = {}
    # 机票
    flight = call_tuniu("flight", "searchLowestPriceFlight", {
        "departureCityName": ORIGIN, "arrivalCityName": city, "departureDate": day,
    })
    if flight and isinstance(flight.get("data"), list):
        rows = flight.get("data", [])
        prices = []
        for f in rows:
            try:
                p = float(f.get("basePrice", 0))
            except (ValueError, TypeError):
                p = 0
            if 0 < p < 10000:
                prices.append(p)
        if prices:
            out["flight_low"] = min(prices)
            out["flight_high"] = max(prices)
            out["flight_date"] = day
    # 火车
    train = call_tuniu("train", "searchLowestPriceTrain", {
        "departureCityName": ORIGIN, "arrivalCityName": city,
        "departureDate": day, "searchType": "5",
    })
    if train and isinstance(train.get("data"), list):
        rows = train.get("data", [])
        prices = []
        for t in rows:
            pd = t.get("price", {})
            for k in ("yzPrice", "wzPrice", "rwPrice", "ywPrice", "gjrwPrice"):
                try:
                    p = float(pd.get(k, 0))
                except (ValueError, TypeError):
                    p = 0
                if 0 < p < 5000:
                    prices.append(p)
        if prices:
            out["train_low"] = min(prices)
            out["train_high"] = max(prices)
            out["train_date"] = day
    out["origin"] = ORIGIN
    return out


def collect_city(city: str, only: str | None, refresh: bool, cache: dict) -> tuple[str, dict]:
    """采集单个城市全部数据，带缓存。"""
    result: dict = {"city": city, "updated_at": time.strftime("%Y-%m-%d %H:%M")}
    tasks = {
        "ticket": (f"ticket:{city}", lambda: collect_tickets(city)),
        "hotel": (f"hotel:{city}", lambda: collect_hotels(city)),
        "holiday": (f"holiday:{city}", lambda: collect_holidays(city)),
        "transport": (f"transport:{city}", lambda: collect_transport(city)),
    }
    for kind, (ckey, fn) in tasks.items():
        if only and only != kind:
            continue
        if not refresh and ckey in cache:
            result[kind] = cache[ckey]
            continue
        data = fn()
        result[kind] = data
        cache[ckey] = data
    return city, result


def main() -> int:
    parser = argparse.ArgumentParser(description="途牛旅行数据采集")
    parser.add_argument("--cities", nargs="*", help="指定城市，默认全部")
    parser.add_argument("--only", choices=["ticket", "hotel", "holiday", "transport"], help="只采集某类")
    parser.add_argument("--refresh", action="store_true", help="忽略缓存强制刷新")
    parser.add_argument("--workers", type=int, default=4, help="并发数（默认4）")
    args = parser.parse_args()

    cities = args.cities or ALL_CITIES
    cities = [c for c in cities if c in ALL_CITIES]
    if not cities:
        print("没有可采集的城市")
        return 1

    cache = load_cache()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    print(f"开始采集 {len(cities)} 个城市，并发 {args.workers}...", flush=True)
    collected: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(collect_city, c, args.only, args.refresh, cache): c
            for c in cities
        }
        done = 0
        for fut in as_completed(futures):
            city = futures[fut]
            try:
                _, data = fut.result()
                collected[city] = data
            except Exception as e:
                collected[city] = {"city": city, "error": str(e)}
            done += 1
            if done % 5 == 0 or done == len(cities):
                print(f"  进度 {done}/{len(cities)}", flush=True)

    save_cache(cache)

    # 合并已有输出（支持增量采集）
    merged = {}
    if OUTPUT_FILE.exists():
        try:
            merged = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
        except Exception:
            merged = {}
    for city, data in collected.items():
        if args.only and city in merged:
            merged[city].update(data)
        else:
            merged[city] = data
    OUTPUT_FILE.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    # 汇总统计
    ticket_n = sum(len(v.get("ticket", {})) for v in merged.values())
    hotel_n = sum(1 for v in merged.values() if v.get("hotel"))
    holiday_n = sum(len(v.get("holiday", [])) for v in merged.values())
    transport_n = sum(1 for v in merged.values() if v.get("transport"))
    print(f"\n采集完成：门票条目 {ticket_n}，酒店 {hotel_n} 城，线路 {holiday_n} 条，交通 {transport_n} 城")
    print(f"输出：{OUTPUT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
