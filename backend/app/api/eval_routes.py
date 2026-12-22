"""评测中台接口：查看测试集、执行评测、读取报告。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.eval.datasets import list_cases
from app.eval.runner import get_report, run_suite

router = APIRouter(prefix="/api/eval", tags=["评测中台"])


class RunRequest(BaseModel):
    """评测执行请求。"""

    mode: str = Field(default="rule", description="rule=规则引擎(快/免费) 或 llm=大模型(真实/耗时)")
    case_ids: list[str] | None = Field(default=None, description="指定用例 id，留空表示全部")


@router.get("/cases", summary="查看内置测试集")
def eval_cases() -> dict:
    cases = list_cases()
    return {
        "cases": cases,
        "count": len(cases),
        "categories": sorted({c["category"] for c in cases}),
    }


@router.post("/run", summary="执行评测（批量跑测试集）")
def eval_run(req: RunRequest) -> dict:
    if req.mode not in ("rule", "llm"):
        raise HTTPException(status_code=400, detail="mode 只能是 rule 或 llm")
    if req.case_ids:
        valid = {c["id"] for c in list_cases()}
        invalid = [x for x in req.case_ids if x not in valid]
        if invalid:
            raise HTTPException(status_code=400, detail=f"未知用例 id：{invalid}")
    try:
        return run_suite(mode=req.mode, case_ids=req.case_ids)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"评测执行失败：{exc}") from exc


@router.get("/report", summary="读取最近一次评测报告")
def eval_report() -> dict:
    report = get_report()
    if report is None:
        return {"exists": False, "message": "尚无评测报告，请先执行评测"}
    return {"exists": True, "report": report}


@router.get("/config", summary="评测环境信息")
def eval_config() -> dict:
    return {
        "llm_available": settings.llm_available,
        "llm_model": settings.llm_model,
        "can_run_llm": bool(settings.llm_api_key),
        "hint": (
            "已配置大模型 Key，可选规则/大模型两种模式"
            if settings.llm_api_key
            else "未配置大模型 Key，仅能用规则模式评测"
        ),
    }
