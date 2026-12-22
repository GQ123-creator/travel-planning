"""低速补采门票数据（应对 429 限流）。

与其它数据类型分开，门票接口限流严格，这里用单线程 + 间隔 + 长退避。
只更新 city_data.json 中的 ticket 字段，不影响酒店/线路/交通。

用法：
    python scripts/collect_tickets_slow.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import collect_tuniu as ct

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "tuniu" / "city_data.json"
LOG_FILE = ROOT / "data" / "tuniu" / "tickets.log"

INTERVAL = 3        # 每次成功调用后的间隔（秒）
RETRY_WAIT = 60     # 遇到 429 后的等待（秒）——限流较严格，拉长间隔
MAX_WAIT_ROUNDS = 8  # 429 连续等待最多轮数（约8分钟后跳过该景点）
COOLDOWN = 90       # 启动后先冷却，避免续期限流窗口


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def call_with_backoff(scenic: str) -> dict | None:
    """带 429 长退避的门票查询。"""
    for round_no in range(MAX_WAIT_ROUNDS):
        data = ct.call_tuniu("ticket", "query_cheapest_tickets",
                             {"scenic_name": scenic}, retries=0)
        if data is not None and "tickets" in data:
            return data
        log(f"  {scenic} 第{round_no+1}次失败(可能429)，等待{RETRY_WAIT}s")
        time.sleep(RETRY_WAIT)
    return None


def is_same_scenic(scenic: str, name: str) -> bool:
    key = scenic.replace("景区", "").replace("风景区", "").strip()
    aliases = {
        "秦始皇帝陵博物院": ["兵马俑", "秦始皇帝陵"],
        "大熊猫繁育研究基地": ["熊猫基地", "大熊猫繁育"],
        "东方明珠": ["东方明珠"],
    }
    keys = aliases.get(scenic, [key])
    if not name:
        return False
    return any(k and (k in name or name in k) for k in keys)


def parse_tickets(scenic: str, data: dict) -> dict:
    tickets = data.get("tickets", [])
    exclude = ["讲解", "导览", "套餐", "组合", "体验", "代预约", "深度",
               "游船", "科考", "夜游", "演出", "旅拍"]
    pure, fallback = [], []
    for t in tickets:
        name = t.get("scenicName", "")
        resname = t.get("resName", "")
        if not is_same_scenic(scenic, name):
            continue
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
        elif "票" in resname:
            pure.append(item)
    matched = pure or fallback
    if matched:
        matched.sort(key=lambda x: x[0])
        return {
            "price": matched[0][0], "count": len(matched),
            "sample": matched[0][1][:40], "date": matched[0][2],
        }
    return {}


def main() -> int:
    if not DATA_FILE.exists():
        log("数据文件不存在，请先运行 collect_tuniu.py")
        return 1
    all_data = json.loads(DATA_FILE.read_text(encoding="utf-8"))

    log(f"启动：先冷却 {COOLDOWN}s 让限流窗口恢复...")
    time.sleep(COOLDOWN)

    total = sum(len(v) for v in ct.CITY_SCENICS.values())
    done = 0
    got = 0
    for city, scenics in ct.CITY_SCENICS.items():
        result = {}
        for scenic in scenics:
            done += 1
            data = call_with_backoff(scenic)
            if data:
                parsed = parse_tickets(scenic, data)
                if parsed:
                    result[scenic] = parsed
                    got += 1
                    log(f"[{done}/{total}] {city}/{scenic} ¥{parsed['price']}")
            time.sleep(INTERVAL)
        if result:
            all_data.setdefault(city, {})["ticket"] = result
            # 每个城市即时保存，避免中断丢失
            DATA_FILE.write_text(json.dumps(all_data, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"--- {city} 完成，累计 {got}/{total} 个景点 ---")

    log(f"门票补采完成：{got}/{total} 个景点")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
