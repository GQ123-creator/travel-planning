"""领域数据模型：需求 → 意图 → 检索 → 行程 → 校验，全链路强类型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class TravelRequest(BaseModel):
    """用户原始出行需求。"""

    destination: str = Field(default="", description="目的地城市，留空表示由系统自主推荐")
    origin: str = Field(default="上海", description="出发城市")
    start_date: str = Field(default="", description="出发日期 YYYY-MM-DD，可为空")
    days: int = Field(default=3, ge=1, le=15, description="出行天数")
    budget: float = Field(default=3000, gt=0, description="总预算（元）")
    travelers: int = Field(default=1, ge=1, le=20, description="出行人数")
    transport: Literal["高铁", "飞机", "自驾", "不限"] = Field(default="高铁")
    preferences: list[str] = Field(default_factory=list, description="偏好：人文/自然/网红/轻松/徒步/美食")
    dining: str = Field(default="当地特色", description="饮食偏好")
    accommodation: str = Field(default="舒适型", description="住宿偏好")
    pace: Literal["轻松", "适中", "密集"] = Field(default="适中")
    avoid: list[str] = Field(default_factory=list, description="不想要的景点或类型")
    extra: str = Field(default="", description="补充说明")
    selected_attractions: list[str] = Field(
        default_factory=list,
        description="自选必去景点名单；非空时进入自选景点模式，总数不得超过 3×天数",
    )


class ParsedIntent(BaseModel):
    """需求解析 Agent 的输出。"""

    destination: str
    season: str = ""
    themes: list[str] = Field(default_factory=list)
    budget_per_day: float = 0
    pace: str = "适中"
    transport: str = "高铁"
    constraints: list[str] = Field(default_factory=list)
    summary: str = ""


class RagHit(BaseModel):
    """RAG 检索命中片段。"""

    source: str
    category: str
    content: str
    score: float = 0.0
    # 命中依据：标注最终由多路融合（vector/keyword/kg）还是精排（rerank）产出
    score_source: str = Field(default="keyword", description="命中依据：keyword/vector/kg/hybrid/rerank")


class Attraction(BaseModel):
    """候选景点。"""

    name: str
    city: str
    category: str = "人文"
    duration: float = 2.0
    ticket: float = 0.0
    popularity: float = 0.5
    open_time: str = "09:00-17:00"
    area: str = "市中心"
    description: str = ""
    tags: list[str] = Field(default_factory=list)


class ActivityItem(BaseModel):
    """行程中的一个时间段活动。"""

    period: Literal["上午", "下午", "晚上"]
    title: str
    location: str = ""
    duration: float = 1.5
    cost: float = 0.0
    category: str = ""
    note: str = ""


class DayPlan(BaseModel):
    """单日行程。"""

    day: int
    date: str = ""
    theme: str = ""
    morning: ActivityItem | None = None
    afternoon: ActivityItem | None = None
    evening: ActivityItem | None = None
    meals: list[str] = Field(default_factory=list)
    hotel_area: str = ""
    transport_note: str = ""
    estimated_cost: float = 0.0
    load_score: float = Field(default=0.0, description="行程负荷 0~1，越大越累")


class BudgetItem(BaseModel):
    category: str
    amount: float
    note: str = ""
    # 阶段4新增：数据来源标注，tuniu=真实采集价 / estimate=估算 / mixed=混合
    data_source: str = Field(default="estimate", description="数据来源：tuniu/estimate/mixed")


class BudgetBreakdown(BaseModel):
    items: list[BudgetItem] = Field(default_factory=list)
    total: float = 0.0
    budget: float = 0.0
    within_budget: bool = True
    suggestion: str = ""


class IterationStep(BaseModel):
    """Agent Loop 每一轮的思考轨迹。"""

    round: int
    phase: Literal["思考", "行动", "观察", "修正", "完成"]
    thought: str = ""
    action: str = ""
    observation: str = ""
    decision: str = ""


class ToolCallRecord(BaseModel):
    """ReAct 循环中一次工具调用的完整记录。"""

    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: str = ""
    ok: bool = True


class TravelPlan(BaseModel):
    """最终旅行方案。"""

    id: str
    title: str
    destination: str
    summary: str = ""
    days: int
    daily_plans: list[DayPlan] = Field(default_factory=list)
    budget: BudgetBreakdown = Field(default_factory=BudgetBreakdown)
    tips: list[str] = Field(default_factory=list)
    request: TravelRequest
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    iterations: list[IterationStep] = Field(default_factory=list)
    rag_sources: list[str] = Field(default_factory=list)
    mode: str = "rule"
    # 以下为 ReAct 引擎新增字段，全部可选以兼容旧历史方案
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    reasoning: str = ""
    truncated: bool = False


class PlanResponse(BaseModel):
    """规划接口统一返回。"""

    plan: TravelPlan
    iterations: list[IterationStep] = Field(default_factory=list)
    rag_hits: list[RagHit] = Field(default_factory=list)
    engine: str = "rule"
    fell_back: bool = Field(default=False, description="LLM 引擎是否失败后降级为规则引擎")


class ModifyRequest(BaseModel):
    """二次修改请求。"""

    plan_id: str
    action: Literal[
        "重新规划", "增加景点", "删除景点", "切换节奏", "调整预算", "补充要求"
    ]
    target: str = ""
    value: str = ""


class ChatModifyRequest(BaseModel):
    """对话式修改请求：用户用自然语言描述改动。"""

    plan_id: str
    message: str = Field(default="", description="自然语言修改指令")


class ChatMessage(BaseModel):
    """一轮对话消息。"""

    role: Literal["user", "assistant"]
    content: str
    action: str = ""  # 若被解析为结构化修改，记录命中的动作
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


class ChatModifyResponse(BaseModel):
    """对话式修改返回：方案 + 助手回复 + 完整对话历史。"""

    plan: TravelPlan
    reply: str
    action: str = ""
    fell_back: bool = False
    messages: list[ChatMessage] = Field(default_factory=list)
    engine: str = "rule"


class HistoryItem(BaseModel):
    """历史记录摘要。"""

    id: str
    title: str
    destination: str
    days: int
    budget: float
    created_at: str


class KnowledgeUpload(BaseModel):
    """知识库文档上传。"""

    filename: str
    content: str
    category: str = "攻略"


class HealthResponse(BaseModel):
    status: str
    llm: bool
    rag: str
    cache: str
    mode: str


# ---------- 行程领域辅助函数：统一遍历、门票合计与负荷口径 ----------

PERIOD_SLOTS = (("morning", "上午"), ("afternoon", "下午"), ("evening", "晚上"))
MAX_ATTRACTIONS_PER_DAY = 3


def selection_limit(days: int) -> int:
    """自选景点模式的总数上限：每天最多 3 个，N 天最多 3N 个。"""
    return MAX_ATTRACTIONS_PER_DAY * max(days, 1)


def iter_activities(day: DayPlan) -> list[ActivityItem]:
    """按 上午 → 下午 → 晚上 顺序返回当天非空活动。"""
    return [act for field, _ in PERIOD_SLOTS if (act := getattr(day, field)) is not None]


def total_tickets(plans: list[DayPlan]) -> float:
    """行程内单人门票合计。"""
    return sum(act.cost for plan in plans for act in iter_activities(plan))


def day_load_score(day: DayPlan) -> float:
    """当天行程负荷 0~1：总游玩时长 / 10 小时，封顶 1。"""
    return round(min(sum(act.duration for act in iter_activities(day)) / 10, 1.0), 2)
