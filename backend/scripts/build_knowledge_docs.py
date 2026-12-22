"""把途牛采集数据转换为知识库可用的 Markdown 补充文档。

生成的文档采用独立章节结构，不污染 extract_attractions 依赖的
"- 景点：门票X元...建议游玩Y小时" 格式，因此不会破坏规划器的景点抽取。

用法：
    python scripts/build_knowledge_docs.py              # 生成全部城市的补充文档
    python scripts/build_knowledge_docs.py --city 成都   # 只生成一个
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "tuniu" / "city_data.json"
OUT_DIR = ROOT / "data" / "knowledge"
# 新增城市的基础攻略模板（无原文档时生成完整文档）
NEW_CITY_BASE = {
    "黄山": {
        "desc": "黄山以奇松、怪石、云海、日出著称，徽派古村落宏村西递环绕，适合自然徒步与摄影。",
        "food": "臭鳜鱼、毛豆腐、黄山烧饼、徽州刀板香。汤口镇与屯溪老街餐馆集中。",
        "stay": "汤口镇（近景区南大门，登山起点）、屯溪区（市区交通枢纽、性价比高）、宏村住宿（古村体验）。",
        "tips": "登山需一整天，索道可省体力；山顶温差大需带外套；雨后台风季多云雾，日出看运气。旺季提前订山顶酒店。",
        "routes": "经典2日：D1 云谷索道上山-始信峰-光明顶；D2 迎客松-玉屏索道下山-宏村。轻松3日：D1 屯溪老街；D2 黄山一日；D3 宏村西递。",
    },
    "桂林": {
        "desc": "桂林以喀斯特山水甲天下，漓江、遇龙河、龙脊梯田构成经典山水画卷，适合休闲观景与摄影。",
        "food": "桂林米粉、啤酒鱼、荔浦芋扣肉、油茶。阳朔西街与正阳步行街小吃集中。",
        "stay": "桂林市区（中心广场/两江四湖附近，交通方便）、阳朔西街（夜生活丰富、近漓江）、龙脊梯田民宿（观景）。",
        "tips": "漓江游船需提前订票；遇龙河竹筏人工撑筏更有意境；4-10月为最佳季节；阳朔西街商业化较重。",
        "routes": "经典3日：D1 象鼻山-两江四湖；D2 漓江精华游-阳朔西街；D3 遇龙河-十里画廊。加龙脊梯田需4日。",
    },
    "三亚": {
        "desc": "三亚是热带海滨度假胜地，阳光沙滩、海岛潜水、免税购物一应俱全，适合度假放松与亲子。",
        "food": "海鲜加工、椰子鸡、清补凉、抱罗粉。第一市场与火车头万人海鲜广场可自选加工。",
        "stay": "亚龙湾（沙滩质量最好、高端酒店集中）、海棠湾（近免税城、较安静）、大东海/三亚湾（性价比高、近市区）。",
        "tips": "海鲜加工问清加工费；潜水选正规渠道；夏季炎热注意防晒；冬季为旺季价格高需早订。",
        "routes": "度假4日：D1 亚龙湾；D2 蜈支洲岛；D3 南山文化旅游区-天涯海角；D4 免税城-返程。",
    },
}


def fmt_price(v) -> str:
    try:
        n = float(v)
    except (ValueError, TypeError):
        return ""
    return f"{n:.0f}" if n == int(n) else f"{n:.1f}"


def build_tuniu_block(city: str, data: dict) -> str:
    """生成单个城市的途牛实时参考章节。"""
    lines = ["", "## 途牛实时参考（价格仅供参考，以实时查询为准）", ""]

    # 门票
    tickets = data.get("ticket", {})
    if tickets:
        lines.append("### 景点门票起价（途牛实时）")
        lines.append("")
        for scenic, info in tickets.items():
            price = fmt_price(info.get("price", 0))
            note = f"，{info.get('count')} 种票型" if info.get("count", 0) > 1 else ""
            lines.append(f"- {scenic}：途牛起价 ¥{price}{note}")
        lines.append("")

    # 酒店
    hotel = data.get("hotel", {})
    if hotel and (hotel.get("low") or hotel.get("representatives")):
        lines.append("### 住宿价格参考（途牛实时）")
        lines.append("")
        low, high = fmt_price(hotel.get("low", 0)), fmt_price(hotel.get("high", 0))
        if low and high:
            lines.append(f"- 参考价格区间：约 ¥{low}–¥{high}/晚（查询日 {hotel.get('check_in', '')}）")
        areas = hotel.get("areas", [])
        if areas:
            lines.append(f"- 热门商圈：{'、'.join(areas[:5])}")
        for rep in hotel.get("representatives", [])[:3]:
            p = fmt_price(rep.get("price", 0))
            lines.append(f"- {rep.get('name')}（{rep.get('star')}，{rep.get('area')}，约 ¥{p}/晚，评分 {rep.get('score')}）")
        lines.append("")

    # 线路
    holidays = data.get("holiday", [])
    if holidays:
        lines.append("### 当地线路参考（途牛实时）")
        lines.append("")
        for h in holidays[:3]:
            p = fmt_price(h.get("price", 0))
            days = h.get("days", "")
            lines.append(f"- {h.get('name')}｜{days}天｜¥{p}起")
        lines.append("")

    # 交通
    transport = data.get("transport", {})
    if transport and (transport.get("flight_low") or transport.get("train_low")):
        lines.append("### 交通票价参考（途牛实时）")
        lines.append("")
        origin = transport.get("origin", "上海")
        fl, fh = fmt_price(transport.get("flight_low", 0)), fmt_price(transport.get("flight_high", 0))
        tl, th = fmt_price(transport.get("train_low", 0)), fmt_price(transport.get("train_high", 0))
        if fl:
            lines.append(f"- {origin}出发机票：¥{fl}起（区间 ¥{fl}–¥{fh}）")
        if tl:
            lines.append(f"- {origin}出发火车：¥{tl}起（区间 ¥{tl}–¥{th}）")
        lines.append("")

    return "\n".join(lines)


def build_base_doc(city: str) -> str:
    """为新增城市生成基础攻略文档（六段结构）。"""
    base = NEW_CITY_BASE[city]
    lines = [
        f"# {city}旅行攻略",
        "",
        "## 城市特点",
        base["desc"],
        "",
        "## 核心景点",
        "- 待补充：请按「景点名：门票X元，HH:MM-HH:MM，类别，建议游玩N小时，位于区域」格式添加",
        "",
        "## 美食推荐",
        base["food"],
        "",
        "## 住宿区域",
        base["stay"],
        "",
        "## 季节与避坑",
        base["tips"],
        "",
        "## 经典路线",
        base["routes"],
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成知识库补充文档")
    parser.add_argument("--city", help="只处理指定城市")
    args = parser.parse_args()

    if not DATA_FILE.exists():
        print(f"数据文件不存在：{DATA_FILE}，请先运行 collect_tuniu.py")
        return 1
    data_all = json.loads(DATA_FILE.read_text(encoding="utf-8"))

    cities = [args.city] if args.city else list(data_all.keys())
    changed = 0
    created = 0
    for city in cities:
        data = data_all.get(city, {})
        block = build_tuniu_block(city, data)
        if not block.strip():
            print(f"跳过 {city}：无有效数据")
            continue
        path = OUT_DIR / f"{city}.md"
        if path.exists():
            text = path.read_text(encoding="utf-8")
            # 幂等：移除旧的途牛章节后重新追加
            marker = "## 途牛实时参考"
            if marker in text:
                text = text.split(marker)[0].rstrip()
            path.write_text(text.rstrip() + "\n" + block + "\n", encoding="utf-8")
            changed += 1
        else:
            # 新增城市：生成基础文档 + 途牛数据
            if city in NEW_CITY_BASE:
                base = build_base_doc(city)
                path.write_text(base + "\n" + block + "\n", encoding="utf-8")
                created += 1
            else:
                print(f"跳过 {city}：无原文档且无基础模板")
                continue
        if args.city:
            print(f"=== {city} 生成预览 ===")
            print(block[:1200])

    print(f"\n完成：更新 {changed} 个城市文档，新建 {created} 个城市文档")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
