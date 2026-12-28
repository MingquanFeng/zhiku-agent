# Spec-0016: 知识库管理页面支持修改与删除

## 1. 目标与非目标（Specify）
- **核心目标**：在前端接入后端既有的 `PATCH /api/v1/knowledge-bases/{id}` 与 `DELETE /api/v1/knowledge-bases/{id}`，允许用户在「知识库管理」页重命名/修改知识库说明，以及安全确认后删除知识库。
- **明确不做（Non-Goals）**：
  - 不修改后端接口（后端 `knowledge_bases.py` 与 `service.py` 已完整支持）。
  - 不删除用户本地原始文件（遵循 PRD 4.3 与 `AGENTS.md`）。
- **影响面清单**：
  - `frontend/src/types/api.ts`
  - `frontend/src/services/api.ts`
  - `frontend/src/stores/app.ts`
  - `frontend/src/components/KnowledgeWorkspace.vue`

## 2. 方案选型（Plan）
- **采用方案**：
  - 在「知识库管理」页头操作区增加「编辑」「删除」按钮，与「健康检查」「重建索引」同高对齐。
  - 点击「编辑」展开内联表单卡片（名称 + 说明 + 保存/取消）；点击「删除」展示内联二次确认条（明确告知仅移除知识库与索引，不动本地原文件），确认后删除并自动切换至剩余首个知识库或空状态。
- **备选方案与取舍**：
  - 放弃 `window.confirm()`：Tauri WebView 原生弹窗样式不统一且不利于无障碍与键盘交互。
- **安全与权限影响**：内联二次确认防误删，后端仅清理 SQLite/向量索引记录，不触碰用户原文件。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [x] 步骤 1：编写 Spec-0016
- [ ] 步骤 2：更新 `types/api.ts`、`services/api.ts`、`stores/app.ts`、`KnowledgeWorkspace.vue`
- [ ] 验收 1：`cd frontend && npm run build:app` 构建并自动覆盖 `~/Desktop/Zhiku.app`
- [ ] 验收 2：`sh scripts/check-agent-docs.sh` 与 `uv run pytest -q` 通过
