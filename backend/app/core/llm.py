"""统一的 LLM 调用封装：OpenAI 兼容接口，失败返回 None 交由调用方降级。

所有需要大模型的模块（意图解析、总结、对话修改、ReAct 引擎）
都通过这里获取客户端或一次性补全，避免各自重复创建客户端与重复捕获异常。
"""

from __future__ import annotations

from app.config import settings


def get_client(timeout: int = 30, max_retries: int = 0):
    """创建 OpenAI 兼容客户端；未配置 Key、缺依赖或初始化失败返回 None。"""
    if not settings.llm_available:
        return None
    try:
        from openai import OpenAI

        return OpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=timeout,
            max_retries=max_retries,
        )
    except Exception:
        return None


def complete(
    prompt: str,
    *,
    model: str | None = None,
    temperature: float = 0.6,
    timeout: int = 30,
) -> str | None:
    """单轮文本补全；不可用或失败返回 None（调用方走规则降级）。"""
    client = get_client(timeout=timeout)
    if client is None:
        return None
    try:
        resp = client.chat.completions.create(
            model=model or settings.llm_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
        )
        return (resp.choices[0].message.content or "").strip() or None
    except Exception as exc:
        print(f"[LLM] 调用失败，走降级路径：{str(exc)[:120]}")
        return None
