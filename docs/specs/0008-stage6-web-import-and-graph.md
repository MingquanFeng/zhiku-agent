# Spec-0008: 阶段六扩展能力——网页 URL 导入与知识图谱（M-02 / M-11）

## 1. 目标与非目标（Specify）
- **核心目标**：
  1. **网页 URL 导入（M-02）**：扩展 `POST /api/v1/documents/import` 支持 `urls` 字段，安全抓取 `http/https` 网页并提取标题与结构化正文（Markdown 标题 + 文本），保留原始 URL 作为 `source_uri`。
  2. **知识图谱（M-11）**：在 SQLite 中新增 `knowledge_nodes` 与 `knowledge_edges` 表，支持从知识库文档/标题路径/笔记自动构建概念与关联图谱（推断边标为 `suggested`），并支持人工确认与手动建边。
- **明确不做（Non-Goals）**：不做大规模互联网爬虫或无头浏览器渲染 JS 站点，不引入 Neo4j 等独立图数据库，前端采用结构化节点/关系视图而非重型力导向画布库。
- **影响面清单**：
  - 后端：`backend/knowledge/ingestion.py`、`backend/api/routes/documents.py`、`backend/notes/models.py`、`backend/notes/graph.py`（新增）、`backend/api/routes/graph.py`（新增）、`backend/api/app.py`、Alembic 迁移、`backend/tests/test_web_import_and_graph.py`（新增）
  - 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/KnowledgeWorkspace.vue`、`frontend/src/components/NotesWorkspace.vue`

## 2. 方案选型（Plan）
- **采用方案**：使用 Python 标准库 `html.parser` + `urllib.request` 抓取并清洗静态网页，零新增第三方依赖；图谱数据落入 `backend/notes/models.py`，通过 `/api/v1/graph` 提供构建、查询与边确认接口。
- **备选方案与取舍**：引入 `beautifulsoup4` / `trafilatura` / `vis-network` 会增加依赖体积，违背 Ponytail 最小依赖原则；标准库方案已满足静态文章与结构化关系需求。
- **安全与权限影响**：URL 导入严格校验仅允许 `http://` 与 `https://` 协议，超时 15 秒并限制单页最大读取字节（2MB），防止 `file://` 等本地协议绕过沙箱。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：实现 `ingestion.py` 网页抓取清洗与 `documents.py` `urls` 字段支持。
- [ ] 步骤 2：新增 `KnowledgeNode`/`KnowledgeEdge` 模型与 Alembic 迁移，实现 `backend/notes/graph.py` 与 `backend/api/routes/graph.py`。
- [ ] 步骤 3：编写 `backend/tests/test_web_import_and_graph.py`（本地 `http.server` 测试网页导入，不依赖外网）。
- [ ] 步骤 4：在前端接入「网页链接」导入标签与「知识图谱」构建/查询/确认面板。
- [ ] 验收 1：`uv run pytest -q` 全绿通过。
- [ ] 验收 2：`cd frontend && npm run build` 与 `sh scripts/check-agent-docs.sh` 全绿通过，并提交推送。
