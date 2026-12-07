"""全局配置测试（M-19）。"""

from pathlib import Path

from backend.core.config import Settings, get_settings
from backend.knowledge.ingestion import managed_root


def test_settings_defaults(monkeypatch):
    monkeypatch.delenv("ZHIKU_DATABASE_URL", raising=False)
    monkeypatch.delenv("ZHIKU_DATA_DIR", raising=False)

    settings = Settings(_env_file=None)
    assert settings.database_url == "sqlite:///zhiku.db"
    assert settings.data_dir == Path("data")


def test_settings_env_override_and_managed_root(monkeypatch, tmp_path):
    db_url = f"sqlite:///{tmp_path / 'custom.db'}"
    monkeypatch.setenv("ZHIKU_DATABASE_URL", db_url)
    monkeypatch.setenv("ZHIKU_DATA_DIR", str(tmp_path))

    settings = get_settings()
    assert settings.database_url == db_url
    assert settings.data_dir == tmp_path
    assert managed_root() == tmp_path / "managed"
