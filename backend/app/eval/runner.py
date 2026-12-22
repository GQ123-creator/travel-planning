"""评测执行引擎：批量跑内置测试集，采集指标、时延与异常，生成并持久化报告。

两种运行模式：
- rule：临时用规则引擎跑（不消耗 Token、快），评估系统结构与逻辑质量
- llm：用当前 .env 配置的大模型跑（真实但慢、消耗 Token）

报告写入 data/eval/report.json，前端通过 /api/eval/report 读取最近一次结果。
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime

from app.config import DATA_DIR, settings
from app.core.agent import agent
from app.eval.datasets import CASES, EvalCase, build_request
from app.eval.metrics import evaluate_response
from app.models import PlanResponse

EVAL_DIR = DATA_DIR / "eval"
REPORT_PATH = EVAL_DIR / "report.json"
EVAL_DIR.mkdir(parents=True, exist_ok=True)


def _set_llm(enabled: bool) -> None:
    """临时切换 use_llm（不写回 .env，仅本次进程生效）。"""
    settings.use_llm = enabled


def _run_one(case: EvalCase) -> dict:
    """执行单个用例，返回含评测分数的结果。"""
    request = build_request(case)
    started = time.perf_counter()
    error = ""
    resp: PlanResponse | None = None
    try:
        resp = agent.plan(request)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    latency_ms = (time.perf_counter() - started) * 1000

    base = {
        "case_id": case.id,
        "name": case.name,
        "category": case.category,
        "expectation": case.expectation,
        "latency_ms": round(latency_ms, 1),
        "destination": request.destination or "(自主推荐)",
        "error": error,
    }
    if resp is None:
        base.update({
            "total_score": 0.0,
            "dimensions": {},
            "metrics": [],
            "plan_id": "",
            "status": "error",
        })
        return base

    evaluation = evaluate_response(resp, latency_ms=latency_ms, max_iterations=settings.max_iterations)
    base.update(evaluation)
    base["plan_id"] = resp.plan.id
    base["actual_destination"] = resp.plan.destination
    base["status"] = "ok"
    return base


def run_suite(mode: str = "rule", case_ids: list[str] | None = None) -> dict:
    """批量执行评测集。

    Args:
        mode: "rule" 或 "llm"
        case_ids: 指定用例 id；None 表示全部
    """
    original_llm = settings.use_llm
    target_cases = [c for c in CASES if not case_ids or c.id in case_ids]
    # llm 模式要求确实配置了 Key；否则自动降级为规则引擎
    use_llm = mode == "llm" and bool(settings.llm_api_key)
    _set_llm(use_llm)
    started = time.perf_counter()
    results: list[dict] = []
    try:
        for case in target_cases:
            results.append(_run_one(case))
    finally:
        _set_llm(original_llm)

    total_ms = (time.perf_counter() - started) * 1000
    ok = [r for r in results if r["status"] == "ok"]
    dims: dict[str, list[float]] = {}
    for r in ok:
        for k, v in r.get("dimensions", {}).items():
            dims.setdefault(k, []).append(v)
    dim_avg = {k: round(sum(v) / len(v), 1) for k, v in dims.items()}
    overall = round(sum(r["total_score"] for r in ok) / len(ok), 1) if ok else 0.0

    report = {
        "id": uuid.uuid4().hex[:10],
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "llm" if use_llm else "rule",
        "requested_mode": mode,
        "model": settings.llm_model if use_llm else "内置规则引擎",
        "case_count": len(results),
        "success_count": len(ok),
        "failure_count": len(results) - len(ok),
        "total_duration_ms": round(total_ms, 1),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in ok) / len(ok), 1) if ok else 0.0,
        "overall_score": overall,
        "dimensions": dim_avg,
        "results": results,
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def get_report() -> dict | None:
    """读取最近一次报告；不存在返回 None。"""
    if not REPORT_PATH.exists():
        return None
    try:
        return json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None
