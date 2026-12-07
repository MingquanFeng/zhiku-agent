"""数据存储基座（M-19）。

SQLite 保存业务数据及向量关联标识（PRD 28.1），
向量数据由独立的本地向量存储组件管理。
"""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.core.config import get_settings

DATABASE_URL = get_settings().database_url

engine = create_engine(DATABASE_URL, echo=False)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """业务模块 ORM 基类。"""


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：请求级数据库会话。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session_factory():
    """FastAPI 依赖：后台任务用的会话工厂（请求会话关闭后仍可开新会话）。"""
    return SessionLocal
