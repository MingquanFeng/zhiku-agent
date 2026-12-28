"""阶段七评估系统测试（M-17）。"""

from backend.tests.test_agent_qa import _seed_and_index


def test_evaluation_seed_run_and_metrics(client, kb_id) -> None:
    _seed_and_index(client, kb_id)

    seed_res = client.post(
        "/api/v1/evaluations/cases/seed", json={"knowledge_base_id": kb_id}
    )
    assert seed_res.status_code == 200
    cases = seed_res.json()
    assert len(cases) >= 2
    assert any(c["expect_abstention"] for c in cases)

    run_res = client.post(
        "/api/v1/evaluations/run",
        json={"knowledge_base_id": kb_id, "strategy": "hybrid"},
    )
    assert run_res.status_code == 201
    ev = run_res.json()
    assert ev["strategy"] == "hybrid"
    assert ev["total_cases"] == len(cases)
    assert ev["passed_cases"] >= 1
    assert ev["hit_rate_at_5"] == 1.0
    assert ev["citation_validity"] == 1.0

    # 验证 vector 相似度阈值生效：少量文档库对无关问题也能正确拒答
    vec_res = client.post(
        "/api/v1/evaluations/run",
        json={"knowledge_base_id": kb_id, "strategy": "vector"},
    )
    assert vec_res.status_code == 201
    vec_ev = vec_res.json()
    assert vec_ev["hit_rate_at_5"] == 1.0
    assert vec_ev["abstention_accuracy"] == 1.0
    assert vec_ev["passed_cases"] == len(cases)

    kw_res = client.post(
        "/api/v1/evaluations/run",
        json={"knowledge_base_id": kb_id, "strategy": "keyword"},
    )
    assert kw_res.status_code == 201

    runs = client.get(f"/api/v1/evaluations/runs?knowledge_base_id={kb_id}").json()
    assert len(runs) == 3

    # 空知识库验证拒答准确率 = 1.0
    empty_kb = client.post("/api/v1/knowledge-bases", json={"name": "空白库"}).json()
    empty_run = client.post(
        "/api/v1/evaluations/run",
        json={"knowledge_base_id": empty_kb["id"], "strategy": "hybrid"},
    )
    assert empty_run.status_code == 201
    assert empty_run.json()["abstention_accuracy"] == 1.0
