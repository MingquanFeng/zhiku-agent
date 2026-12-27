# Spec-0001: 桌面客户端 MVP（M-18 三栏主界面、知识库管理与引用溯源问答）

## 1. 目标与非目标（Specify）
- **核心目标**：落地 `zhiku-agent` 阶段三桌面客户端 MVP，提供本地可用的知识库管理、文档/文本导入与索引状态查看、基于知识库范围的 Agent 问答，以及可点击的右侧引用原文溯源面板。
- **明确不做（Non-Goals）**：暂不实现深度研究（P1）、知识笔记编辑（P1）、学习中心（P2）、完整 12 项设置中心与后端 SSE 增量推流改造（本轮复用已有的同步/轮询接口 `POST /api/v1/runs` 与 `GET /api/v1/ingestion-jobs/{job_id}`）。
- **影响面清单**：
  - 后端：`backend/api/app.py`（补充本地开发与 Tauri 宿主所需的 `CORSMiddleware`）。
  - 前端：`frontend/src/style.css`（或全局样式 Token）、`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/views/HomeView.vue` 及核心组件（左侧导航、知识库/文档工作区、问答工作区、右侧引用预览面板）。

## 2. 方案选型（Plan）
- **采用方案**：在现有 `HomeView.vue` 基础上采用「左侧导航栏 + 中间工作区（知识库文档 / 智能问答双视图切换）+ 右侧可折叠引用溯源面板」三栏桌面布局，使用 Pinia 统一管理知识库、文档、导入轮询、问答会话与引用预览状态；全部 UI 样式使用 4px 递减间距 Token（`--sp-1`～`--sp-8`）与深浅色语义色板。
- **备选方案与取舍**：拆分为多个独立路由页面虽可行，但会割裂“边看文档/边问答/边看右侧引用原文”的桌面工作流，且增加路由切换状态同步成本，故采用单工作台三栏架构（保持 `frontend/src/router/index.ts` 静态导入）。
- **安全与权限影响**：不涉及新增第三方依赖或外部云端传输；CORS 仅放行本地回环端口与 `tauri://localhost` 宿主源，保持本地服务不向公网开放。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：在 `backend/api/app.py` 补充本地 `CORSMiddleware`（`127.0.0.1` / `localhost` / `tauri://localhost`）。
- [ ] 步骤 2：在 `frontend/src/styles/tokens.css` 与 `App.vue` 建立 4px 间距标尺与深浅色语义主题变量（含 `:focus-visible`、无内联间距 style、零 Emoji 图标）。
- [ ] 步骤 3：完善 `frontend/src/types/api.ts`、`frontend/src/services/api.ts` 与 `frontend/src/stores/app.ts` 对接知识库、导入、文档片段、问答与引用详情接口。
- [ ] 步骤 4：实现三栏工作台 `HomeView.vue` 及子组件（`SidebarNav.vue`、`KnowledgeWorkspace.vue`、`ChatWorkspace.vue`、`CitationDrawer.vue`），支持知识库创建/选择/重建索引、本地路径/文本导入与状态轮询、IME 安全回车提交、点击引用 `[n]` 联动右侧原文预览及窄屏响应式折叠。
- [ ] 验收 1：`cd frontend && npm run build`（含 `vue-tsc --noEmit`）零报错通过。
- [ ] 验收 2：`uv run pytest -q` 与 `sh scripts/check-agent-docs.sh` 全绿通过。
