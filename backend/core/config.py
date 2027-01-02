"""全局运行配置（M-19）：统一收口环境变量与本地路径配置。"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZHIKU_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///zhiku.db"
    data_dir: Path = Path("data")

    # LLM 网关配置（默认 local 离线模式，配置 openai 即走兼容接口）
    llm_provider: str = "local"  # local | openai
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 30.0

    # Agent 运行时护栏（M-07/M-10）
    agent_max_steps: int = 4
    context_token_budget: int = 6000
    vector_min_similarity: float = 0.46

    # Embedding 与 Reranker 可插拔配置（Spec 0020）
    embedding_provider: str = "hash"  # hash | openai | ollama
    embedding_base_url: str = ""
    embedding_model: str = "text-embedding-3-small"
    reranker_provider: str = "lexical"  # lexical | api
    reranker_base_url: str = ""
    reranker_model: str = "BAAI/bge-reranker-v2-m3"


def get_settings() -> Settings:
    """读取当前生效配置（不缓存，确保测试与运行期环境变量切换即时生效）。"""
    return Settings()


def apply_runtime_overrides(
    settings: Settings,
    overrides: dict | None,
    *,
    keychain_api_key: str | None = None,
) -> Settings:
    """将数据库中的非敏感运行期覆盖项与钥匙串密钥合并到 Settings（环境变量优先级更高）。"""
    updates: dict = {}
    if overrides:
        allowed = {
            "llm_provider",
            "llm_base_url",
            "llm_model",
            "llm_timeout_seconds",
            "agent_max_steps",
            "context_token_budget",
            "vector_min_similarity",
            "embedding_provider",
            "embedding_base_url",
            "embedding_model",
            "reranker_provider",
            "reranker_base_url",
            "reranker_model",
        }
        updates.update(
            {k: v for k, v in overrides.items() if k in allowed and v is not None}
        )
    if not settings.llm_api_key and keychain_api_key:
        updates["llm_api_key"] = keychain_api_key
    return settings.model_copy(update=updates) if updates else settings
