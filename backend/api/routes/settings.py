"""系统非敏感配置读写接口（M-01/M-18）。

严禁在接口中返回或落盘真实 API Key（docs/01-AI-SAFETY-LOOP.md）。
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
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
    embedding_provider: str = "hash"
    embedding_base_url: str = ""
    embedding_model: str = "text-embedding-3-small"
    reranker_provider: str = "lexical"
    reranker_base_url: str = ""
    reranker_model: str = "BAAI/bge-reranker-v2-m3"


class SettingsUpdate(BaseModel):
    llm_provider: Literal["local", "openai"] | None = None
    llm_base_url: str | None = Field(default=None, min_length=1, max_length=500)
    llm_model: str | None = Field(default=None, min_length=1, max_length=200)
    llm_timeout_seconds: float | None = Field(default=None, ge=1.0, le=300.0)
    agent_max_steps: int | None = Field(default=None, ge=1, le=10)
    context_token_budget: int | None = Field(default=None, ge=500, le=262144)
    llm_api_key: str | None = Field(default=None, max_length=500)
    embedding_provider: Literal["hash", "openai", "ollama"] | None = None
    embedding_base_url: str | None = Field(default=None, max_length=500)
    embedding_model: str | None = Field(default=None, max_length=200)
    reranker_provider: Literal["lexical", "api"] | None = None
    reranker_base_url: str | None = Field(default=None, max_length=500)
    reranker_model: str | None = Field(default=None, max_length=200)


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
        embedding_provider=cfg.embedding_provider,
        embedding_base_url=cfg.embedding_base_url,
        embedding_model=cfg.embedding_model,
        reranker_provider=cfg.reranker_provider,
        reranker_base_url=cfg.reranker_base_url,
        reranker_model=cfg.reranker_model,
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


@router.post("/test-embedding")
def test_embedding_connection(db: Session = Depends(get_db)) -> dict:
    """探测当前配置的 Embedding 模型连通性与向量维度（Spec 0020）。"""
    import time
    from backend.knowledge.embedding import resolve_embedding_provider

    t0 = time.perf_counter()
    provider = resolve_embedding_provider(db)
    try:
        res = provider.embed_batch(["知库连通性探测文本"])
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Embedding 调用失败: {exc}") from exc
    return {
        "ok": True,
        "model": res.model,
        "dim": res.dim,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


class BackupItemOut(BaseModel):
    filename: str
    size_bytes: int
    created_at: str


class RestoreRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)


class RestoreResultOut(BaseModel):
    restored_from: str
    pre_restore_backup: str


def _resolve_sqlite_db_path(db: Session) -> Path:
    bind = db.get_bind()
    db_file = getattr(getattr(bind, "url", None), "database", None)
    if not db_file or db_file == ":memory:":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "当前为内存数据库，不支持磁盘备份与恢复",
        )
    path = Path(db_file).expanduser().resolve()
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "数据库文件不存在")
    return path


def _backup_sqlite_file(src_path: Path, dst_path: Path) -> None:
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(src_path)) as src_conn, sqlite3.connect(str(dst_path)) as dst_conn:
        src_conn.backup(dst_conn)


def _format_backup_item(p: Path) -> BackupItemOut:
    stat = p.stat()
    ts = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    return BackupItemOut(filename=p.name, size_bytes=stat.st_size, created_at=ts)


@router.get("/backups", response_model=list[BackupItemOut])
def list_backups(db: Session = Depends(get_db)) -> list[BackupItemOut]:
    """列出本地数据库备份文件（按时间倒序，Spec 0019）。"""
    db_path = _resolve_sqlite_db_path(db)
    backup_dir = db_path.parent / "backups"
    if not backup_dir.is_dir():
        return []
    files = sorted(
        (p for p in backup_dir.iterdir() if p.is_file() and p.suffix == ".db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [_format_backup_item(p) for p in files]


@router.post("/backups", response_model=BackupItemOut, status_code=status.HTTP_201_CREATED)
def create_backup(db: Session = Depends(get_db)) -> BackupItemOut:
    """使用 SQLite 在线热备份 API 创建本地快照（Spec 0019）。"""
    db_path = _resolve_sqlite_db_path(db)
    backup_dir = db_path.parent / "backups"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
    dst = backup_dir / f"zhiku_backup_{stamp}.db"
    _backup_sqlite_file(db_path, dst)
    return _format_backup_item(dst)


@router.post("/backups/restore", response_model=RestoreResultOut)
def restore_backup(
    payload: RestoreRequest, db: Session = Depends(get_db)
) -> RestoreResultOut:
    """校验备份完整性后安全恢复，并自动先保存一份恢复前快照（Spec 0019）。"""
    db_path = _resolve_sqlite_db_path(db)
    backup_dir = (db_path.parent / "backups").resolve()
    name = payload.filename.strip()
    if "/" in name or "\\" in name or ".." in name or not name.endswith(".db"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "非法的备份文件名")
    target = (backup_dir / name).resolve()
    if target.parent != backup_dir or not target.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "指定的备份文件不存在")

    try:
        with sqlite3.connect(str(target)) as check_conn:
            row = check_conn.execute("PRAGMA integrity_check").fetchone()
            if not row or str(row[0]).lower() != "ok":
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "备份文件完整性校验失败")
    except sqlite3.DatabaseError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"备份文件损坏: {exc}") from exc

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
    pre_name = f"pre_restore_{stamp}.db"
    _backup_sqlite_file(db_path, backup_dir / pre_name)
    db.close()
    _backup_sqlite_file(target, db_path)
    return RestoreResultOut(restored_from=name, pre_restore_backup=pre_name)
