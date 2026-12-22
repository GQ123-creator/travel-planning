"""真向量与重排序：百炼 text-embedding-v3 + text-rerank。

设计原则（与项目「接口先降级处理」一致）：
1. 本模块只负责「调用真实 API」，任何网络/鉴权/格式异常都向上抛，
   由 knowledge.py 捕获后降级为内置哈希向量 / 跳过 rerank，绝不中断规划。
2. 复用现有 LLM_API_KEY / LLM_BASE_URL，不引入新的配置项。
3. embedding 结果落本地缓存（data/vectordb/embedding_cache.json），
   同一段文本只计费一次，重复启动不再请求。
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import ClassVar

import httpx

from app.config import VECTORDB_DIR, settings

CACHE_PATH = VECTORDB_DIR / "embedding_cache.json"
EMBED_BATCH = 10  # 百炼 embeddings 单批上限（保守取值）
REQUEST_TIMEOUT = 15.0


def _load_cache() -> dict[str, list[float]]:
    try:
        if CACHE_PATH.exists():
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


class _CacheStore:
    """线程安全的 embedding 本地缓存。"""

    def __init__(self) -> None:
        self._data = _load_cache()
        self._lock = threading.Lock()
        self._dirty = False

    def get(self, text: str) -> list[float] | None:
        with self._lock:
            return self._data.get(self._key(text))

    def put_many(self, items: dict[str, list[float]]) -> None:
        with self._lock:
            self._data.update(items)
            self._dirty = True

    def flush(self) -> None:
        with self._lock:
            if not self._dirty:
                return
            try:
                CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
                CACHE_PATH.write_text(
                    json.dumps(self._data, ensure_ascii=False), encoding="utf-8"
                )
                self._dirty = False
            except Exception as exc:
                print(f"[Embedding] 缓存落盘失败（不影响检索）：{exc}")

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.md5(text.encode("utf-8")).hexdigest()


_cache = _CacheStore()


class DashScopeEmbedding:
    """OpenAI 兼容的百炼 text-embedding-v3，可直接注入 Chroma 作 embedding_function。"""

    def __init__(self, model: str | None = None) -> None:
        self.model = model or settings.embedding_model
        self.base_url = settings.llm_base_url.rstrip("/")
        self.api_key = settings.llm_api_key
        if not self.api_key:
            raise RuntimeError("未配置 LLM_API_KEY，无法启用真向量")

    def __call__(self, input: list[str]) -> list[list[float]]:
        texts = [t[:2000] for t in input]  # 超长文本截断，避免 400
        result: list[list[float] | None] = [None] * len(texts)
        pending: dict[str, list[int]] = {}
        for idx, text in enumerate(texts):
            cached = _cache.get(text)
            if cached is not None:
                result[idx] = cached
            else:
                pending.setdefault(text, []).append(idx)

        if pending:
            keys = list(pending)
            for start in range(0, len(keys), EMBED_BATCH):
                batch = keys[start : start + EMBED_BATCH]
                vectors = self._embed_batch(batch)
                fresh: dict[str, list[float]] = {}
                for text, vec in zip(batch, vectors, strict=False):
                    fresh[text] = vec
                    for idx in pending[text]:
                        result[idx] = vec
                _cache.put_many(fresh)
            _cache.flush()

        # 理论上不会残留 None；若某条 API 返回缺失，用零向量兜底而不是抛异常中断
        dim = len(next((v for v in result if v is not None), [0.0]))
        return [v if v is not None else [0.0] * dim for v in result]

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        resp = httpx.post(
            f"{self.base_url}/embeddings",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={"model": self.model, "input": batch},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
        data = payload.get("data")
        if not isinstance(data, list) or not data:
            raise RuntimeError(f"embedding 返回为空：{str(payload)[:200]}")
        ordered = sorted(data, key=lambda x: x.get("index", 0))
        return [item["embedding"] for item in ordered]

    def embed_query(self, input: list[str]) -> list[list[float]]:
        """Chroma 1.5+ 查询链路调用 embed_query，与写入共用同一向量函数。"""
        return self(input)

    def name(self) -> str:
        return f"dashscope_{self.model}"


class DashScopeRerank:
    """百炼文本精排（默认 qwen3-rerank），主模型失败自动降级到 gte-rerank-v2。

    两个模型都走 dashscope 原生端点 /api/v1/services/rerank/text-rerank/text-rerank，
    请求体是 input.query + input.documents 结构（非 OpenAI 兼容格式）。
    全部失败时向上抛异常，由调用方跳过 rerank 段，不影响检索可用性。
    """

    MODELS: ClassVar[list[str]] = ["qwen3-rerank", "gte-rerank-v2"]

    def __init__(self, model: str = "qwen3-rerank") -> None:
        self.model = model
        self.api_key = settings.llm_api_key
        # 从 compatible-mode/v1 还原 dashscope 原生域名
        self.base_url = settings.llm_base_url.replace("/compatible-mode/v1", "").rstrip("/")
        if not self.api_key:
            raise RuntimeError("未配置 LLM_API_KEY，无法启用 rerank")

    def rerank(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]]:
        """返回 [(原始下标, 相关度)]，按相关度降序，长度 <= top_n。"""
        if not documents:
            return []
        models = [self.model] + [m for m in self.MODELS if m != self.model]
        last_error: Exception | None = None
        for model in models:
            try:
                return self._rerank_once(model, query, documents, top_n)
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f"所有 rerank 模型均失败：{last_error}")

    def _rerank_once(self, model: str, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]]:
        resp = httpx.post(
            f"{self.base_url}/api/v1/services/rerank/text-rerank/text-rerank",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "input": {"query": query, "documents": documents[:50]},
                "parameters": {"return_documents": False, "top_n": min(top_n, 50)},
            },
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
        results = payload.get("output", {}).get("results")
        if not isinstance(results, list):
            raise TypeError(f"rerank 返回结构异常（results 应为列表）：{str(payload)[:200]}")
        ranked = [
            (int(r.get("index", 0)), float(r.get("relevance_score", 0.0)))
            for r in results
            if str(r.get("index", "")).lstrip("-").isdigit()
        ]
        return sorted(ranked, key=lambda x: x[1], reverse=True)[:top_n]

    def name(self) -> str:
        return f"dashscope_{self.model}"


def build_embedding_function():
    """Key 有效时返回真 embedding，否则返回 None（上层用哈希向量降级）。"""
    if not settings.llm_available:
        return None
    try:
        return DashScopeEmbedding()
    except Exception as exc:
        print(f"[Embedding] 真向量不可用，降级哈希向量：{exc}")
        return None


def build_reranker():
    """Key 有效时返回 reranker，否则返回 None（上层跳过精排）。"""
    if not settings.llm_available:
        return None
    try:
        return DashScopeRerank()
    except Exception:
        return None
