"""系统钥匙串密钥管理（M-15/M-18，docs/01-AI-SAFETY-LOOP.md 生产密钥零落盘）。

在 macOS 上通过原生 `/usr/bin/security` 将敏感凭据存入 Keychain，
严禁写入 SQLite 数据库、配置文件或日志。
"""

import subprocess
import sys

_SERVICE = "zhiku-agent"
_ACCOUNT = "llm_api_key"


def get_llm_api_key() -> str:
    """从 macOS Keychain 读取 API Key；未配置或非 macOS 返回空字符串。"""
    if sys.platform != "darwin":
        return ""
    try:
        res = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                _SERVICE,
                "-a",
                _ACCOUNT,
                "-w",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def set_llm_api_key(api_key: str) -> None:
    """将 API Key 写入或更新到 macOS Keychain。"""
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError("api_key must not be empty")
    if sys.platform != "darwin":
        raise RuntimeError("keychain storage is only supported on macOS")
    res = subprocess.run(
        [
            "/usr/bin/security",
            "add-generic-password",
            "-U",
            "-s",
            _SERVICE,
            "-a",
            _ACCOUNT,
            "-w",
            cleaned,
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if res.returncode != 0:
        raise RuntimeError("failed to save api key to macOS Keychain")


def delete_llm_api_key() -> None:
    """从 macOS Keychain 删除已存 API Key。"""
    if sys.platform != "darwin":
        return
    subprocess.run(
        [
            "/usr/bin/security",
            "delete-generic-password",
            "-s",
            _SERVICE,
            "-a",
            _ACCOUNT,
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )
