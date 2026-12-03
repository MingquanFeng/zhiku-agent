"""健康检查接口测试。"""

from fastapi.testclient import TestClient

from backend.api.app import app


def test_health() -> None:
    client = TestClient(app)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
