"""测试夹具：内存 SQLite + 建表。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.app import app
from backend.storage.db import Base, get_db, get_session_factory


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # 托管文件复制根目录隔离到临时目录
    monkeypatch.setenv("ZHIKU_DATA_DIR", str(tmp_path))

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
    app.dependency_overrides[get_session_factory] = lambda: TestSession
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    test_engine.dispose()


@pytest.fixture()
def kb_id(client) -> int:
    resp = client.post(
        "/api/v1/knowledge-bases", json={"name": "测试知识库"}
    )
    assert resp.status_code == 201
    return resp.json()["id"]
