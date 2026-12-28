# Spec-0012: 桌面端界面安全录入 API Key（macOS Keychain）

## 1. 目标与非目标（Specify）
- **核心目标**：允许用户在 `Zhiku.app` 的「系统设置 -> 模型网关设置」密码框直接输入 API Key，保存时写入 macOS 系统钥匙串（Keychain），不落盘数据库、不在接口/前端回显明文，并支持一键清除。
- **明确不做（Non-Goals）**：不将 Key 写入 SQLite `settings` 表或 `.env`；接口永不返回明文或部分明文字符。
- **影响面清单**：
  - 后端：`backend/core/secrets.py`（新增）、`backend/core/config.py`、`backend/api/routes/settings.py`、`backend/agent/runtime.py`、`backend/knowledge/maintenance.py`、`backend/tests/test_settings_api.py`
  - 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/SettingsWorkspace.vue`

## 2. 方案选型（Plan）
- **采用方案**：通过 macOS 标准命令行 `/usr/bin/security` 操作 Generic Password（service=`zhiku-agent`, account=`llm_api_key`），零新增第三方依赖；环境变量 `ZHIKU_LLM_API_KEY` 优先级高于 Keychain；`PATCH /api/v1/settings` 接收可选 `llm_api_key` 写入 Keychain 并返回 `has_api_key: bool`。
- **备选方案与取舍**：引入 `keyring` 第三方库会增加打包依赖；macOS 桌面端原生自带 `/usr/bin/security` 最轻量可控。
- **安全与权限影响**：符合 `docs/01-AI-SAFETY-LOOP.md` 生产密钥零落盘原则。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：新增 `backend/core/secrets.py` 并在 `config.py`、`settings.py`、`runtime.py`、`maintenance.py` 接入 Keychain 读取与更新。
- [ ] 步骤 2：在 `SettingsWorkspace.vue` 增加密码输入框与「清除 Key」按钮，提交后立即清空前端输入缓冲。
- [ ] 步骤 3：补充 `test_settings_api.py` 单测，跑通 `pytest`、`npm run build`、`check-agent-docs.sh` 并重新打包 `Zhiku.app` 到桌面。
