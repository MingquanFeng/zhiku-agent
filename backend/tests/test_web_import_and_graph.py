"""阶段六扩展能力测试：网页 URL 导入与知识图谱（M-02 / M-11）。"""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


def test_web_url_import_and_knowledge_graph(client, kb_id) -> None:
    html_body = (
        "<html><head><title>LangGraph 状态机</title>"
        "<script>console.log('ignored')</script></head>"
        "<body><h1>Checkpointer 机制</h1>"
        "<p>Checkpointer 负责持久化状态。</p></body></html>"
    ).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html_body)

        def log_message(self, format, *args):  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        imp = client.post(
            "/api/v1/documents/import",
            json={
                "knowledge_base_id": kb_id,
                "urls": [{"url": f"http://127.0.0.1:{port}/article"}],
            },
        )
        assert imp.status_code == 201
        job = client.get(f"/api/v1/ingestion-jobs/{imp.json()['job_id']}").json()
        assert job["status"] == "completed"
    finally:
        server.shutdown()
        server.server_close()

    docs = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}").json()
    assert len(docs) == 1
    assert "LangGraph 状态机" in docs[0]["title"]

    # 构建知识图谱并确认建议边
    built = client.post("/api/v1/graph/build", json={"knowledge_base_id": kb_id})
    assert built.status_code == 200
    g = built.json()
    assert len(g["nodes"]) >= 2
    assert len(g["edges"]) >= 1
    assert g["edges"][0]["status"] == "suggested"

    edge_id = g["edges"][0]["id"]
    conf = client.patch(f"/api/v1/graph/edges/{edge_id}", json={"status": "confirmed"})
    assert conf.status_code == 200
    assert conf.json()["status"] == "confirmed"
