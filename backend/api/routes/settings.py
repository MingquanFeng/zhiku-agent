"""系统非敏感配置读写接口（M-01/M-18）。

严禁在接口中返回或落盘真实 API Key（docs/01-AI-SAFETY-LOOP.md）。
"""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core import secrets
from backend.core.config import apply_runtime_overrides, get_settings
from backend.core.db import get_db
from backend.knowledge.models import Setting

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])

RUNTIME_OVERRIDES_KEY = "runtime_overrides"


class SettingsOut(BaseModel):
    llm_provider: str
    llm_base_url: str
    llm_model: str
    llm_timeout_seconds: float
    agent_max_steps: int
    context_token_budget: int
    data_dir: str
    has_api_key: bool


class SettingsUpdate(BaseModel):
    llm_provider: Literal["local", "openai"] | None = None
    llm_base_url: str | None = Field(default=None, min_length=1, max_length=500)
    llm_model: str | None = Field(default=None, min_length=1, max_length=200)
    llm_timeout_seconds: float | None = Field(default=None, ge=1.0, le=300.0)
    agent_max_steps: int | None = Field(default=None, ge=1, le=10)
    context_token_budget: int | None = Field(default=None, ge=500, le=128000)
    llm_api_key: str | None = Field(default=None, max_length=500)


def _get_overrides(db: Session) -> dict:
    row = db.execute(
        select(Setting).where(Setting.key == RUNTIME_OVERRIDES_KEY)
    ).scalar_one_or_none()
    return dict(row.value or {}) if row else {}


def _to_out(db: Session) -> SettingsOut:
    cfg = apply_runtime_overrides(
        get_settings(),
        _get_overrides(db),
        keychain_api_key=secrets.get_llm_api_key(),
    )
    return SettingsOut(
        llm_provider=cfg.llm_provider,
        llm_base_url=cfg.llm_base_url,
        llm_model=cfg.llm_model,
        llm_timeout_seconds=cfg.llm_timeout_seconds,
        agent_max_steps=cfg.agent_max_steps,
        context_token_budget=cfg.context_token_budget,
        data_dir=str(cfg.data_dir),
        has_api_key=bool(cfg.llm_api_key),
    )


@router.get("", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)) -> SettingsOut:
    """获取当前生效的非敏感系统配置。"""
    return _to_out(db)


@router.patch("", response_model=SettingsOut)
def update_settings(
    payload: SettingsUpdate, db: Session = Depends(get_db)
) -> SettingsOut:
    """更新并持久化非敏感运行期配置；若传入 llm_api_key 则写入系统钥匙串。"""
    updates = payload.model_dump(exclude_unset=True)
    raw_key = updates.pop("llm_api_key", None)
    if isinstance(raw_key, str) and raw_key.strip():
        secrets.set_llm_api_key(raw_key.strip())

    if updates:
        row = db.execute(
            select(Setting).where(Setting.key == RUNTIME_OVERRIDES_KEY)
        ).scalar_one_or_none()
        if row is None:
            row = Setting(key=RUNTIME_OVERRIDES_KEY, value=updates)
            db.add(row)
        else:
            merged = dict(row.value or {})
            merged.update(updates)
            row.value = merged
        db.commit()
    return _to_out(db)


@router.delete("/api-key", response_model=SettingsOut)
def clear_api_key(db: Session = Depends(get_db)) -> SettingsOut:
    """清除保存在系统钥匙串中的 API Key。"""
    secrets.delete_llm_api_key()
    return _to_out(db)
