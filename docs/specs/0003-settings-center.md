# Spec-0003: 基础设置页与非敏感配置读写（M-18 / M-01）

## 1. 目标与非目标（Specify）
- **核心目标**：补齐阶段三 P0 的设置界面与后端配置读写接口，支持在桌面端查看本地数据目录、模型连通状态，以及配置模型提供方（`local` / `openai`）、模型名称、超时、Agent 最大步数与上下文 Token 预算。
- **明确不做（Non-Goals）**：不在数据库或前端明文存储/回显 `llm_api_key`（密钥仍严格由环境变量 `ZHIKU_LLM_API_KEY` 提供）；暂不做多套预设 Profile 或独立弹窗设置中心。
- **影响面清单**：
  - 后端：`backend/api/routes/settings.py`（新增）、`backend/api/app.py`、`backend/agent/runtime.py`（读取数据库非敏感覆盖项）、`backend/tests/test_settings_api.py`（新增）
  - 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/SidebarNav.vue`、`frontend/src/components/SettingsWorkspace.vue`（新增）、`frontend/src/views/HomeView.vue`

## 2. 方案选型（Plan）
- **采用方案**：复用 `backend/knowledge/models.py` 既有的 `settings` 表，以 `key="runtime_overrides"` 存储非敏感配置 JSON；新增 `GET /api/v1/settings` 与 `PATCH /api/v1/settings`，前端采用分组卡片布局（通用外观 / 模型网关 / Agent 与上下文预算）。
- **备选方案与取舍**：直接写回 `.env` 文件会破坏配置优先级且易在打包态/只读目录失败，故复用已有 `settings` 表。
- **安全与权限影响**：严禁 `GET` 返回或 `PATCH` 接收真实 API Key，仅返回 `has_api_key: bool` 状态标识，符合生产密钥零落盘规范。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：新增 `backend/api/routes/settings.py` 并挂载到 `backend/api/app.py`，在 `backend/agent/runtime.py` 合并读取非敏感覆盖项。
- [ ] 步骤 2：新增 `backend/tests/test_settings_api.py` 覆盖读取、更新与密钥脱敏断言。
- [ ] 步骤 3：新增 `SettingsWorkspace.vue` 并接入 `SidebarNav.vue`、`HomeView.vue`、`stores/app.ts`、`services/api.ts`、`types/api.ts`。
- [ ] 验收 1：`uv run pytest -q` 全绿通过。
- [ ] 验收 2：`cd frontend && npm run build` 与 `sh scripts/check-agent-docs.sh` 全绿通过。
