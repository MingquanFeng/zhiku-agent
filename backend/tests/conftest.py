"""测试夹具：内存 SQLite + 建表。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.app import app
from backend.storage.db import Base, get_db


@pytest.fixture()
def client():
    test_engine = create_engine(
        "sqlite://",  # 独立内存库，避免污染 zhiku.db
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # 共享单连接，保证内存库在同一事务视图
    )
    Base.metadata.create_all(test_engine)
    TestSession = sessionmaker(
        bind=test_engine, autoflush=False, expire_on_commit=False
    )

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    test_engine.dispose()
