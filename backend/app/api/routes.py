"""REST API：规划、二次修改、历史记录、知识库管理、系统状态。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.cache.cache import cache
from app.config import HISTORY_DIR, settings
from app.core.agent import agent
from app.core.chat_modify import (
    build_reply,
    load_history,
    parse_instruction,
    save_history,
)
from app.core.tool_registry import tool_registry
from app.models import (
    MAX_ATTRACTIONS_PER_DAY,
    ChatMessage,
    ChatModifyRequest,
    ChatModifyResponse,
    HealthResponse,
    HistoryItem,
    KnowledgeUpload,
    ModifyRequest,
    PlanResponse,
    TravelPlan,
    TravelRequest,
    selection_limit,
)
from app.rag.knowledge import knowledge
from app.rag.parsers import MAX_FILE_BYTES, SUPPORTED_EXTENSIONS, ParseError

router = APIRouter(prefix="/api", tags=["智能旅行规划"])


def _history_path(plan_id: str) -> Path:
    return HISTORY_DIR / f"{plan_id}.json"


def _save_history(plan: TravelPlan) -> None:
    _history_path(plan.id).write_text(
        json.dumps(plan.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    cache.set(f"plan:{plan.id}", plan.model_dump(), ttl=86400)


def _load_plan(plan_id: str) -> TravelPlan:
    """按 id 读取方案：优先缓存，其次历史文件；都没有返回 404。"""
    raw = cache.get(f"plan:{plan_id}")
    if raw is None and _history_path(plan_id).exists():
        raw = json.loads(_history_path(plan_id).read_text(encoding="utf-8"))
    if raw is None:
        raise HTTPException(status_code=404, detail="未找到该方案")
    return TravelPlan.model_validate(raw)


@router.get("/config", summary="前端配置（不暴露密钥本身）")
def frontend_config() -> dict:
    """下发前端所需的功能开关。高德 Key 只下发存在性与 JS Key（JS Key 可公开）。"""
    js_key = os.getenv("AMAP_JS_KEY", "")
    rest_key = settings.amap_key or js_key
    return {
        "amap_enabled": bool(rest_key),
        "amap_js_key": js_key or rest_key,  # JS API Key 设计上可公开；无专用JS Key时退回REST Key
        "chat_enabled": True,
        "version": "v2-phase6",
    }


@router.get("/health", response_model=HealthResponse, summary="系统状态")
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        llm=settings.llm_available,
        rag=knowledge.stats()["vector_backend"],
        cache=cache.backend,
        mode="llm" if settings.llm_available else "rule",
    )


@router.post("/plan", response_model=PlanResponse, summary="生成旅行方案")
def create_plan(request: TravelRequest) -> PlanResponse:
    selected = list(dict.fromkeys(name.strip() for name in request.selected_attractions if name.strip()))
    if selected:
        if not request.destination:
            raise HTTPException(status_code=400, detail="自选景点模式需要先选择目的地城市")
        limit = selection_limit(request.days)
        if len(selected) > limit:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"每天最多安排 {MAX_ATTRACTIONS_PER_DAY} 个景点，{request.days} 天最多选择 {limit} 个"
                    f"（当前选择了 {len(selected)} 个）"
                ),
            )
    request.selected_attractions = selected
    try:
        response = agent.plan(request)
        _save_history(response.plan)
        return response
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"规划失败：{exc}") from exc


@router.post("/modify", response_model=PlanResponse, summary="二次修改方案")
def modify_plan(req: ModifyRequest) -> PlanResponse:
    plan = _load_plan(req.plan_id)
    try:
        response = agent.modify(plan, req)
        _save_history(response.plan)
        return response
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"修改失败：{exc}") from exc


@router.get("/chat/{plan_id}", summary="读取方案的对话历史")
def get_chat(plan_id: str) -> dict:
    messages = load_history(plan_id)
    return {"plan_id": plan_id, "messages": [m.model_dump() for m in messages]}


@router.post("/chat/modify", response_model=ChatModifyResponse, summary="对话式修改方案")
def chat_modify(req: ChatModifyRequest) -> ChatModifyResponse:
    plan = _load_plan(req.plan_id)

    # 解析自然语言 → 结构化修改（LLM 优先，规则降级）
    modify_req, fell_back = parse_instruction(req.message, plan)
    try:
        # 对话修改走增量快速路径：秒级响应，不触发完整 ReAct 重规划
        response = agent.modify(plan, modify_req, fast=True)
        _save_history(response.plan)
    except Exception as exc:
        # 即便修改失败也要给用户可读回复，不让对话中断
        reply = f"这次调整未能完成（{str(exc)[:60]}），我会保留原方案，你可以换个说法再试。"
        messages = load_history(req.plan_id)
        messages.extend([
            ChatMessage(role="user", content=req.message),
            ChatMessage(role="assistant", content=reply, action="失败降级"),
        ])
        save_history(req.plan_id, messages)
        return ChatModifyResponse(
            plan=plan, reply=reply, action="失败降级", fell_back=True,
            messages=messages, engine=plan.mode,
        )

    reply = build_reply(modify_req.action, modify_req.target, modify_req.value, fell_back)
    messages = load_history(req.plan_id)
    messages.extend([
        ChatMessage(role="user", content=req.message),
        ChatMessage(role="assistant", content=reply, action=modify_req.action),
    ])
    save_history(req.plan_id, messages)
    return ChatModifyResponse(
        plan=response.plan,
        reply=reply,
        action=modify_req.action,
        fell_back=fell_back,
        messages=messages,
        engine=response.engine,
    )


@router.get("/history", response_model=list[HistoryItem], summary="历史方案列表")
def list_history() -> list[HistoryItem]:
    """按创建时间倒序返回历史方案，保证最新生成的方案排在最前。"""
    items: list[HistoryItem] = []
    for path in HISTORY_DIR.glob("*.json"):
        if path.stem.endswith("_chat"):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            items.append(
                HistoryItem(
                    id=data["id"],
                    title=data["title"],
                    destination=data["destination"],
                    days=data["days"],
                    budget=data.get("budget", {}).get("total", 0),
                    created_at=data.get("created_at", ""),
                )
            )
        except Exception:
            continue
    items.sort(key=lambda item: item.created_at, reverse=True)
    return items[:50]


@router.get("/history/{plan_id}", response_model=PlanResponse, summary="读取历史方案")
def get_history(plan_id: str) -> PlanResponse:
    plan = _load_plan(plan_id)
    return PlanResponse(plan=plan, iterations=plan.iterations, engine=plan.mode)


@router.get("/plan/{plan_id}/trace", summary="查看方案的工具调用链与思考轨迹")
def plan_trace(plan_id: str) -> dict:
    """返回方案的完整 ReAct 轨迹。旧方案无新字段时返回空列表，保持兼容。"""
    plan = _load_plan(plan_id)
    return {
        "plan_id": plan.id,
        "engine": plan.mode,
        "reasoning": plan.reasoning,
        "truncated": plan.truncated,
        "tool_calls": [c.model_dump() for c in plan.tool_calls],
        "iterations": [s.model_dump() for s in plan.iterations],
    }


@router.delete("/history/{plan_id}", summary="删除历史方案")
def delete_history(plan_id: str) -> dict:
    _history_path(plan_id).unlink(missing_ok=True)
    cache.delete(f"plan:{plan_id}")
    return {"success": True, "id": plan_id}


@router.post("/knowledge/upload", summary="上传知识文档（纯文本）")
def upload_knowledge(doc: KnowledgeUpload) -> dict:
    count = knowledge.add_document(doc.filename, doc.content, doc.category)
    return {"success": True, "filename": doc.filename, "chunks": count, "stats": knowledge.stats()}


@router.post("/knowledge/upload-file", summary="上传知识文件（txt/doc/docx/pdf）")
async def upload_knowledge_file(file: UploadFile = File(...)) -> dict:
    """上传文件并自动解析入库。

    支持 .txt / .md / .doc / .docx / .pdf，单文件不超过 10MB。
    解析失败时返回明确的中文提示（缺依赖、扫描件、旧版 doc 等）。
    """
    filename = file.filename or "未命名文件"
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"不支持的文件格式 {suffix or '(无扩展名)'}，"
                f"支持：{', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            ),
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="文件超过 10MB 上限，请拆分后再导入")
    try:
        count, file_type = knowledge.add_file(filename, data)
    except ParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "success": True,
        "filename": filename,
        "file_type": file_type,
        "chunks": count,
        "stats": knowledge.stats(),
    }


@router.get("/knowledge/stats", summary="知识库统计")
def knowledge_stats() -> dict:
    return knowledge.stats()


@router.get("/cities", summary="已支持城市")
def supported_cities() -> dict:
    return {"cities": knowledge.known_cities()}


@router.get("/cities/{city}/attractions", summary="城市候选景点（自选景点模式）")
def city_attractions(city: str) -> dict:
    """返回某城市可从知识库抽取的候选景点，供用户勾选必去清单。"""
    if city not in knowledge.known_cities():
        raise HTTPException(status_code=404, detail="暂未收录该城市")
    attractions = knowledge.extract_attractions(city)
    return {"city": city, "attractions": [a.model_dump() for a in attractions]}


@router.get("/tools", summary="可用工具列表")
def available_tools() -> dict:
    """返回 Function Calling 实际注册的工具及其 Schema，与 ReAct 引擎保持一致。"""
    tools = []
    for schema in tool_registry.schemas():
        fn = schema["function"]
        tools.append({"name": fn["name"], "description": fn["description"], "parameters": fn["parameters"]})
    return {"tools": tools, "engine": "react" if settings.llm_available else "rule"}
