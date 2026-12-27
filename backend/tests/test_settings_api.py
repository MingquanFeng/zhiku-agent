"""系统设置接口测试（M-01/M-18）。"""


def test_read_and_update_settings_without_leaking_key(client, monkeypatch) -> None:
    monkeypatch.setenv("ZHIKU_LLM_API_KEY", "sk-secret-do-not-expose-12345")

    res = client.get("/api/v1/settings")
    assert res.status_code == 200
    body = res.json()
    assert body["llm_provider"] == "local"
    assert body["has_api_key"] is True
    assert "sk-secret" not in res.text

    patch_res = client.patch(
        "/api/v1/settings",
        json={
            "llm_model": "gpt-4o",
            "agent_max_steps": 6,
            "context_token_budget": 8000,
        },
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["llm_model"] == "gpt-4o"
    assert updated["agent_max_steps"] == 6
    assert updated["context_token_budget"] == 8000
