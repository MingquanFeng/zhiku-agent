"""阶段六学习辅助与记忆系统测试（M-12 / M-13）。"""

from backend.tests.test_agent_qa import _seed_and_index


def test_memories_crud_and_learning_plan_review_flow(client, kb_id) -> None:
    _seed_and_index(client, kb_id)

    # 1. M-13 记忆系统 CRUD 与启停
    mem_res = client.post(
        "/api/v1/memories",
        json={
            "memory_type": "user",
            "key": "解释风格",
            "content": "优先用简洁要点说明并附示例代码。",
        },
    )
    assert mem_res.status_code == 201
    mem_id = mem_res.json()["id"]

    toggled = client.patch(f"/api/v1/memories/{mem_id}", json={"enabled": False})
    assert toggled.status_code == 200
    assert toggled.json()["enabled"] is False

    assert len(client.get("/api/v1/memories?memory_type=user").json()) == 1

    # 2. M-12 生成学习计划（初始掌握度为 0，status=pending）
    plan_res = client.post(
        "/api/v1/learning/plans",
        json={"knowledge_base_id": kb_id, "goal": "掌握 LangGraph 状态持久化与工具调用", "level": "intermediate"},
    )
    assert plan_res.status_code == 201
    plan = plan_res.json()
    assert len(plan["items"]) >= 1
    assert len(plan["cards"]) >= 1
    assert all(it["mastery_score"] == 0 and it["status"] == "pending" for it in plan["items"])

    # 3. 复习答题推进掌握度与下次复习时间
    card_id = plan["cards"][0]["id"]
    rev1 = client.post(f"/api/v1/learning/cards/{card_id}/review", json={"correct": True})
    assert rev1.status_code == 200
    assert rev1.json()["review_count"] == 1
    assert rev1.json()["correct_count"] == 1

    rev2 = client.post(f"/api/v1/learning/cards/{card_id}/review", json={"correct": True})
    assert rev2.status_code == 200
    assert rev2.json()["correct_count"] == 2

    plans = client.get(f"/api/v1/learning/plans?knowledge_base_id={kb_id}").json()
    assert plans[0]["items"][0]["mastery_score"] >= 80
    assert plans[0]["items"][0]["status"] == "mastered"

    # 4. 删除记忆
    assert client.delete(f"/api/v1/memories/{mem_id}").status_code == 204
