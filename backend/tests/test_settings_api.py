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


def test_patch_and_clear_keychain_api_key_without_db_leak(client, monkeypatch) -> None:
    monkeypatch.delenv("ZHIKU_LLM_API_KEY", raising=False)
    mem_store: dict[str, str] = {}

    monkeypatch.setattr("backend.core.secrets.get_llm_api_key", lambda: mem_store.get("k", ""))
    monkeypatch.setattr("backend.core.secrets.set_llm_api_key", lambda v: mem_store.__setitem__("k", v))
    monkeypatch.setattr("backend.core.secrets.delete_llm_api_key", lambda: mem_store.pop("k", None))

    res = client.patch(
        "/api/v1/settings",
        json={"llm_provider": "openai", "llm_api_key": "test-keychain-token-value"},
    )
    assert res.status_code == 200
    assert res.json()["has_api_key"] is True
    assert "test-keychain-token-value" not in res.text
    assert mem_store["k"] == "test-keychain-token-value"

    cleared = client.delete("/api/v1/settings/api-key")
    assert cleared.status_code == 200
    assert cleared.json()["has_api_key"] is False
    assert "k" not in mem_store
