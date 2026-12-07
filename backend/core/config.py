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


def get_settings() -> Settings:
    """读取当前生效配置（不缓存，确保测试与运行期环境变量切换即时生效）。"""
    return Settings()
