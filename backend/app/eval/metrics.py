"""客观评测指标：不依赖大模型，全部由方案结构与迭代轨迹计算得出。

维度设计（对应系统链路）：
- 结果质量 completeness / budget / pace：行程是否完整、预算是否自洽、节奏是否匹配
- 偏好契合 preference / avoid / diversity：景点类型命中、避坑遵守、去重与多样
- Agent 过程 convergence / repair / stages：迭代收敛、修正有效、阶段完整
- RAG 与工具 rag / tools：城市命中与召回、五类工具调用情况
- 性能 latency：响应时延（由 runner 注入）

每个指标返回 MetricResult(score 0~100, passed, detail)，便于前端逐项展示。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from app.models import PlanResponse, TravelPlan, TravelRequest, iter_activities


@dataclass
class MetricResult:
    """单个指标结果。"""

    key: str
    name: str
    score: float
    detail: str
    passed: bool

    def to_dict(self) -> dict:
        return asdict(self)


def _clamp(x: float) -> float:
    return round(max(0.0, min(100.0, x)), 1)


def _all_activities(plan: TravelPlan) -> list:
    return [act for day in plan.daily_plans for act in iter_activities(day)]


# ---------- 1. 结果质量 ----------

def metric_completeness(resp: PlanResponse) -> MetricResult:
    """行程完整性：天数匹配 + 每日槽位填充率。"""
    p: TravelPlan = resp.plan
    req: TravelRequest = p.request
    day_match = 1.0 if len(p.daily_plans) == req.days else len(p.daily_plans) / max(req.days, 1)
    slots = sum(len(iter_activities(d)) for d in p.daily_plans)
    expected = req.days * 3
    fill = slots / max(expected, 1)
    has_extras = sum(1 for d in p.daily_plans if d.meals and d.hotel_area) / max(len(p.daily_plans), 1)
    score = _clamp(day_match * 40 + fill * 45 + has_extras * 15)
    detail = f"生成 {len(p.daily_plans)}/{req.days} 天，槽位 {slots}/{expected} 填充，餐饮住宿覆盖 {has_extras:.0%}"
    return MetricResult("completeness", "行程完整性", score, detail, len(p.daily_plans) == req.days and fill >= 0.6)


def metric_budget(resp: PlanResponse) -> MetricResult:
    """预算合规：明细求和与 total 一致 + 是否超预算 + 人均日均合理。"""
    p = resp.plan
    items_sum = round(sum(i.amount for i in p.budget.items), 2)
    total = round(p.budget.total, 2)
    consistency = 1.0 if abs(items_sum - total) <= max(1.0, total * 0.01) else 0.0
    within = 1.0 if p.budget.within_budget else 0.5
    per_day = total / max(p.days * p.request.travelers, 1)
    reasonable = 1.0 if 50 <= per_day <= 5000 else 0.5
    score = _clamp(consistency * 50 + within * 35 + reasonable * 15)
    detail = (
        f"明细合计 {items_sum:.0f} / 总额 {total:.0f}（{'一致' if consistency else '不一致'}），"
        f"{'预算内' if p.budget.within_budget else '超预算'}，人均日均 {per_day:.0f} 元"
    )
    return MetricResult("budget", "预算合规", score, detail, consistency == 1.0 and p.budget.within_budget)


def metric_pace(resp: PlanResponse) -> MetricResult:
    """节奏匹配：load_score 应与 pace 大致对应（轻松低、密集高）。"""
    p = resp.plan
    loads = [d.load_score for d in p.daily_plans]
    avg = sum(loads) / max(len(loads), 1)
    pace = p.request.pace
    if pace == "轻松":
        ok = avg <= 0.45
        target = "≤45%"
    elif pace == "密集":
        ok = avg >= 0.55
        target = "≥55%"
    else:
        ok = 0.3 <= avg <= 0.7
        target = "30%~70%"
    score = _clamp(100 if ok else max(30, 100 - abs(avg - (0.3 if pace == "轻松" else 0.6 if pace == "适中" else 0.7)) * 150))
    detail = f"请求节奏「{pace}」(目标 {target})，实际平均负荷 {avg:.0%}"
    return MetricResult("pace", "节奏匹配", score, detail, ok)


# ---------- 2. 偏好契合 ----------

def metric_preference(resp: PlanResponse) -> MetricResult:
    """偏好命中：活动类别落在用户 preferences 里的比例。"""
    p = resp.plan
    prefs = set(p.request.preferences)
    if not prefs:
        return MetricResult("preference", "偏好契合", 100.0, "用户未指定偏好，不适用", True)
    acts = _all_activities(p)
    if not acts:
        return MetricResult("preference", "偏好契合", 0.0, "无活动可评", False)
    hit = sum(1 for a in acts if a.category in prefs)
    ratio = hit / len(acts)
    # 部分活动为美食/住宿类，给予基础分避免过于苛刻
    score = _clamp(ratio * 80 + 20)
    detail = f"{hit}/{len(acts)} 个活动类别命中偏好 {sorted(prefs)}（{ratio:.0%}）"
    return MetricResult("preference", "偏好契合", score, detail, ratio >= 0.3)


def metric_avoid(resp: PlanResponse) -> MetricResult:
    """避坑遵守：avoid 中的景点不应出现。"""
    p = resp.plan
    avoid = p.request.avoid
    if not avoid:
        return MetricResult("avoid", "避坑遵守", 100.0, "用户未指定避开项，不适用", True)
    titles = [a.title for a in _all_activities(p)]
    violations = [x for x in avoid if any(x in t for t in titles)]
    score = 100.0 if not violations else _clamp(100 - len(violations) * 40)
    detail = f"避开项 {avoid}，违规出现 {violations or '无'}"
    return MetricResult("avoid", "避坑遵守", score, detail, not violations)


def metric_diversity(resp: PlanResponse) -> MetricResult:
    """多样性：景点去重 + 类别多样性。"""
    p = resp.plan
    acts = _all_activities(p)
    titles = [a.title for a in acts]
    unique = len(set(titles))
    dedup = unique / max(len(titles), 1)
    categories = {a.category for a in acts if a.category}
    diversity = min(len(categories) / 4, 1.0)
    score = _clamp(dedup * 60 + diversity * 40)
    detail = f"{unique}/{len(titles)} 个不重复活动，涉及 {len(categories)} 类：{sorted(categories)}"
    return MetricResult("diversity", "多样与去重", score, detail, dedup >= 0.85)


# ---------- 3. Agent 过程 ----------

def metric_convergence(resp: PlanResponse, max_iterations: int = 6) -> MetricResult:
    """迭代收敛：是否在轮次上限内完成，轮数是否经济。"""
    iters = resp.iterations
    observe_rounds = [s.round for s in iters if s.phase == "观察"]
    n = len(observe_rounds)
    reached = any(s.phase == "完成" for s in iters)
    converged = reached and n < max_iterations
    score = _clamp(100 if n == 1 and reached else 90 - (n - 1) * 15 if reached else 30)
    detail = f"观察迭代 {n} 轮（上限 {max_iterations}），{'已收敛' if reached else '未正常完成'}"
    return MetricResult("convergence", "迭代收敛", score, detail, converged)


def metric_repair(resp: PlanResponse) -> MetricResult:
    """修正有效性：出现过问题时，修正轮后问题应减少。"""
    iters = resp.iterations
    obs = [s for s in iters if s.phase == "观察"]
    if not obs:
        return MetricResult("repair", "修正有效性", 100.0, "无观察轮次", True)
    # 从 observation 文本中的问题条数近似（分号分隔）
    counts = [len([x for x in s.observation.split("；") if x and "未发现明显问题" not in x]) for s in obs]
    if len(counts) == 1:
        detail = f"仅 1 轮观察，问题数 {counts[0]}，无需修正"
        return MetricResult("repair", "修正有效性", 100.0 if counts[0] == 0 else 80.0, detail, True)
    decreasing = all(counts[i] >= counts[i + 1] for i in range(len(counts) - 1))
    last = counts[-1]
    score = _clamp((100 if decreasing else 55) - last * 10)
    detail = f"各轮问题数 {counts}，{'递减（修正有效）' if decreasing else '未递减'}，末轮剩余 {last}"
    return MetricResult("repair", "修正有效性", score, detail, decreasing and last == 0)


def metric_stages(resp: PlanResponse) -> MetricResult:
    """阶段完整：思考→行动→观察→修正/完成 是否齐备。"""
    phases = {s.phase for s in resp.iterations}
    required = {"思考", "行动", "观察", "完成"}
    have = required & phases
    ratio = len(have) / len(required)
    score = _clamp(ratio * 100)
    detail = f"阶段覆盖 {sorted(have)}，缺失 {sorted(required - have) or '无'}"
    return MetricResult("stages", "阶段完整", score, detail, ratio == 1.0)


# ---------- 4. RAG 与工具 ----------

def metric_rag(resp: PlanResponse) -> MetricResult:
    """RAG：是否命中目标城市知识库 + 召回片段数。"""
    p = resp.plan
    sources = set(p.rag_sources)
    hits = len(resp.rag_hits)
    city_hit = 1.0 if any(p.destination in s for s in sources) else 0.0
    has_source = 1.0 if sources else 0.0
    recall = min(hits / 6, 1.0)
    score = _clamp(city_hit * 50 + has_source * 20 + recall * 30)
    detail = f"目标「{p.destination}」命中={'是' if city_hit else '否'}，来源 {sorted(sources)}，片段 {hits}"
    return MetricResult("rag", "RAG 检索", score, detail, city_hit == 1.0)


def metric_tools(resp: PlanResponse) -> MetricResult:
    """工具调用：从迭代轨迹文本判断五类工具是否被触发。"""
    texts = " ".join(
        f"{s.action} {s.observation} {s.thought}" for s in resp.iterations
    )
    checks = {
        "RAG检索": "检索" in texts or "知识库" in texts,
        "天气": "天气" in texts,
        "交通": "交通" in texts or "分钟" in texts or "高铁" in texts or "飞机" in texts,
        "预算": "预算" in texts,
        "校验": "校验" in texts or "观察" in texts,
    }
    hit = sum(checks.values())
    score = _clamp(hit / len(checks) * 100)
    detail = "、".join(f"{k}{'✓' if v else '✗'}" for k, v in checks.items())
    return MetricResult("tools", "工具调用", score, detail, hit >= 4)


# ---------- 5. 性能 ----------

def metric_latency(latency_ms: float) -> MetricResult:
    """响应时延：单次规划耗时。"""
    if latency_ms <= 3000:
        score, passed = 100.0, True
    elif latency_ms <= 8000:
        score, passed = 80.0, True
    elif latency_ms <= 15000:
        score, passed = 60.0, False
    else:
        score, passed = 40.0, False
    detail = f"规划耗时 {latency_ms:.0f} ms（优秀≤3s / 良好≤8s / 及格≤15s）"
    return MetricResult("latency", "响应时延", score, detail, passed)


# ---------- 汇总 ----------

DIMENSIONS = {
    "结果质量": ["completeness", "budget", "pace"],
    "偏好契合": ["preference", "avoid", "diversity"],
    "Agent过程": ["convergence", "repair", "stages"],
    "RAG与工具": ["rag", "tools"],
    "性能": ["latency"],
}


def evaluate_response(
    resp: PlanResponse,
    latency_ms: float = 0.0,
    max_iterations: int = 6,
) -> dict:
    """对一个规划结果跑全部指标，返回分项 + 维度汇总 + 总分。"""
    metrics: list[MetricResult] = [
        metric_completeness(resp),
        metric_budget(resp),
        metric_pace(resp),
        metric_preference(resp),
        metric_avoid(resp),
        metric_diversity(resp),
        metric_convergence(resp, max_iterations),
        metric_repair(resp),
        metric_stages(resp),
        metric_rag(resp),
        metric_tools(resp),
        metric_latency(latency_ms),
    ]
    by_key = {m.key: m.to_dict() for m in metrics}
    dims = {}
    for dim, keys in DIMENSIONS.items():
        vals = [by_key[k]["score"] for k in keys]
        dims[dim] = round(sum(vals) / len(vals), 1)
    total = round(sum(dims.values()) / len(dims), 1)
    return {
        "metrics": [m.to_dict() for m in metrics],
        "dimensions": dims,
        "total_score": total,
        "passed_count": sum(1 for m in metrics if m.passed),
        "metric_count": len(metrics),
    }
