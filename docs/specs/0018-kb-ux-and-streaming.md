# Spec 0018：文档搜索与单篇删除、历史会话与多库问答、SSE 流式输出、笔记编辑、拖拽与取消导入、全局命令面板

## 1. 背景与目标
针对知库日常高频使用与桌面体验，一次性闭环完成第一、二阶段 6 项核心能力：
1. **文档搜索与单篇删除**：支持按标题关键词筛选文档，安全删除单篇文档记录与对应 FTS5/向量索引（严禁删用户原文件）并自动同步知识库统计。
2. **历史问答会话列表 & 多知识库联合问答**：支持列出/恢复/删除历史会话，前端问答支持多选知识库联合检索。
3. **问答流式输出（SSE Streaming）**：新增 `POST /api/v1/runs/stream` 实时推送阶段状态、增量文本与最终完整结果（保留原 `POST /api/v1/runs` 向后兼容）。
4. **知识笔记在线编辑与 Markdown 渲染**：复用 `renderMarkdown` 渲染笔记正文，并通过 `BaseModal` 接入已有 `PATCH /api/v1/notes/{id}` 实现在线编辑。
5. **拖拽导入文件 & 批量导入中途取消**：新增 `POST /api/v1/ingestion-jobs/{job_id}/cancel` 在导入循环中安全中止剩余项；前端接入 Tauri 文件拖放事件与取消导入按钮。
6. **全局命令面板（`Cmd+K` / `Ctrl+K`）**：新增 `CommandPalette.vue` 支持一键跨工作区/知识库/文档/笔记跳转与快捷操作。

## 2. 涉及文件
- 后端：`backend/knowledge/indexing.py`、`backend/knowledge/service.py`、`backend/knowledge/ingestion.py`、`backend/api/routes/documents.py`、`backend/api/routes/runs.py`、`backend/api/app.py`、`backend/tests/test_ux_features.py`（新增）
- 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/CommandPalette.vue`（新增）、`frontend/src/views/HomeView.vue`、`frontend/src/components/ChatWorkspace.vue`、`frontend/src/components/KnowledgeWorkspace.vue`、`frontend/src/components/NotesWorkspace.vue`

## 3. 验收标准
- `uv run pytest -q` 全部通过（含新增单测覆盖单篇删除、文档搜索、导入取消、历史会话 CRUD、SSE 流式问答）。
- `cd frontend && npm run build` 与 `npm run build:app` 零错误通过并更新 `~/Desktop/Zhiku.app`。
- `sh scripts/check-agent-docs.sh` 通过。
