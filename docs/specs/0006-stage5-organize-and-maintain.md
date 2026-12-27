# Spec-0006: 阶段五收口——知识整理与维护（M-11 / M-14）

## 1. 目标与非目标（Specify）
- **核心目标**：完成阶段五 P1 剩余核心能力：
  1. **M-14 知识维护**：知识库健康检查（重复文档哈希、缺失源文件、解析异常、未索引片段）、文档历史版本查询、单文档哈希变化检测与增量刷新。
  2. **M-11 知识整理**：单文档一键生成摘要笔记（`origin_type="agent_summary"`）、笔记标签过滤与编辑、同库关联文档发现。
- **明确不做（Non-Goals）**：不做后台定时守护线程自动删文件（严守 PRD 20.7 未经授权不得删除原始资料）、不做 P2 可视化知识图谱画布。
- **影响面清单**：
  - 后端：`backend/knowledge/maintenance.py`（新增）、`backend/api/routes/knowledge_bases.py`、`backend/api/routes/documents.py`、`backend/api/routes/notes.py`、`backend/tests/test_maintenance.py`（新增）
  - 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/KnowledgeWorkspace.vue`、`frontend/src/components/NotesWorkspace.vue`

## 2. 方案选型（Plan）
- **采用方案**：基于既有 `Document.content_hash`、`DocumentVersion`、`IndexVersion` 与 `Note` 表实现纯增量维护服务 `maintenance.py` 与 REST 接口；文档摘要复用 `get_llm_client` 统一网关并沉淀为 `origin_type="agent_summary"` 笔记。
- **备选方案与取舍**：引入文件系统 watchdog 守护进程会增加跨平台打包态进程管理复杂度，当前按需触发 `refresh` + `health-check` 更稳健可控。
- **安全与权限影响**：健康检查与文件变化检测仅只读校验 `file://` 路径，绝不修改或删除用户原始文件。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：实现 `backend/knowledge/maintenance.py`（健康检查、版本列表、单文档增量刷新、关联文档检索、文档摘要生成）。
- [ ] 步骤 2：在 `knowledge_bases.py`、`documents.py`、`notes.py` 暴露对应端点，并编写 `backend/tests/test_maintenance.py`。
- [ ] 步骤 3：在 `KnowledgeWorkspace.vue` 与 `NotesWorkspace.vue` 接入健康检查报告、文档摘要/刷新/版本/关联展示与笔记标签编辑筛选。
- [ ] 验收 1：`uv run pytest -q` 全绿通过。
- [ ] 验收 2：`cd frontend && npm run build` 与 `sh scripts/check-agent-docs.sh` 全绿通过，并提交推送。
