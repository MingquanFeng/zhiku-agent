# Spec-0005: 知识笔记与问答/研究沉淀（M-11）

## 1. 目标与非目标（Specify）
- **核心目标**：落地阶段五 M-11 知识笔记管理与问答/研究结果一键沉淀能力，严格区分 `origin_type`（`user_note` / `agent_summary` / `agent_research`），避免原始资料与生成内容混用。
- **明确不做（Non-Goals）**：暂不实现 P2 知识图谱（`knowledge_nodes/edges`）、编辑历史版本表及自动后台写入（遵循 PRD 16.5：仅用户主动点击保存时沉淀）。
- **影响面清单**：
  - 后端：`backend/notes/__init__.py`、`backend/notes/models.py`、`backend/core/migrations/env.py` + Alembic 迁移脚本、`backend/api/routes/notes.py`、`backend/api/app.py`、`backend/tests/test_notes.py`
  - 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/ChatWorkspace.vue`、`frontend/src/components/NotesWorkspace.vue`、`frontend/src/components/SidebarNav.vue`、`frontend/src/views/HomeView.vue`
  - 文档：`docs/modules.yaml`（补充 `backend/notes/` 模块登记）

## 2. 方案选型（Plan）
- **采用方案**：按仓库架构约定新建同级包 `backend/notes/`，复用 `Base` 定义 `notes` 表并生成 Alembic 迁移；通过 `/api/v1/notes` 提供增删改查接口；前端在问答消息底部提供「存为笔记」按钮，并在左侧新增「知识笔记」视图用于浏览与编辑。
- **备选方案与取舍**：直接把笔记混入 `documents` 表会模糊原始资料与生成知识的边界（违反 PRD 16.6 隔离约束），故独立建 `notes` 表。
- **安全与权限影响**：笔记查询与创建校验关联 `knowledge_base_id` 存在性；不改变文件沙箱与密钥边界。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：创建 `backend/notes/models.py`、更新 `migrations/env.py` 并生成 Alembic 迁移，更新 `docs/modules.yaml`。
- [ ] 步骤 2：实现 `backend/api/routes/notes.py`、挂载至 `app.py` 并补充 `backend/tests/test_notes.py`。
- [ ] 步骤 3：实现前端笔记 API、Store 状态、`ChatWorkspace` 一键沉淀按钮与 `NotesWorkspace.vue`。
- [ ] 验收 1：`uv run pytest -q` 全绿通过。
- [ ] 验收 2：`cd frontend && npm run build` 与 `sh scripts/check-agent-docs.sh` 全绿通过。
