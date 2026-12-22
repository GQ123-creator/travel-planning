"""全局配置：只读 .env，零第三方依赖，缺依赖时自动降级。"""

from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv 未安装时不影响运行
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
VECTORDB_DIR = DATA_DIR / "vectordb"
HISTORY_DIR = DATA_DIR / "history"

if load_dotenv:
    load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    """应用配置单例。"""

    def __init__(self) -> None:
        self.llm_api_key: str = os.getenv("LLM_API_KEY", "")
        self.llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
        self.llm_model: str = os.getenv("LLM_MODEL", "deepseek-chat")
        self.use_llm: bool = _env_bool("USE_LLM", False)

        self.use_chroma: bool = _env_bool("USE_CHROMA", False)
        self.embedding_model: str = os.getenv("EMBEDDING_MODEL", "text-embedding-v3")

        self.use_redis: bool = _env_bool("USE_REDIS", False)
        self.redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

        self.amap_key: str = os.getenv("AMAP_KEY", "")
        self.weather_api_key: str = os.getenv("WEATHER_API_KEY", "")

        self.debug: bool = _env_bool("DEBUG", True)
        self.app_host: str = os.getenv("APP_HOST", "0.0.0.0")
        self.app_port: int = int(os.getenv("APP_PORT", "8000"))
        self.max_iterations: int = int(os.getenv("MAX_ITERATIONS", "6"))
        # 快速规划：事实由工具预取后一次成稿，把串行 LLM 调用从最多 8 次降到 1 次
        self.fast_plan: bool = _env_bool("FAST_PLAN", True)
        # 快速成稿专用快模型（qwen-flash 约 3s，远快于 qwen-plus 的 10s+）
        self.fast_llm_model: str = os.getenv("FAST_LLM_MODEL", "qwen-flash")

    @property
    def llm_available(self) -> bool:
        """是否具备真实大模型调用条件。"""
        return self.use_llm and bool(self.llm_api_key)


settings = Settings()

for _d in (DATA_DIR, KNOWLEDGE_DIR, VECTORDB_DIR, HISTORY_DIR):
    _d.mkdir(parents=True, exist_ok=True)
