# Spec-0007: 阶段六——学习辅助与记忆系统（M-12 / M-13）

## 1. 目标与非目标（Specify）
- **核心目标**：
  1. **M-13 记忆系统**：新增 `memories` 表及 `/api/v1/memories` 增删改查/启停接口，并在 `execute_qa_run` 中注入已启用的用户/知识库记忆，与知识库文档严格隔离。
  2. **M-12 学习辅助**：新增 `backend/learning/`（`learning_plans`、`learning_items`、`review_cards` 表）及 `/api/v1/learning/*` 接口，支持基于知识库片段生成学习计划与复习卡片，并通过测试答题推进掌握度与间隔重复时间。
- **明确不做（Non-Goals）**：暂不实现 P2 网页爬虫导入、外部 MCP 接入与图谱画布。
- **影响面清单**：
  - 后端：`backend/agent/models.py`、`backend/agent/runtime.py`、`backend/api/routes/memories.py`、`backend/learning/__init__.py`、`backend/learning/models.py`、`backend/learning/service.py`、`backend/api/routes/learning.py`、`backend/api/app.py`、`backend/core/migrations/env.py` + Alembic 迁移、`backend/tests/test_learning_and_memory.py`
  - 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/LearningWorkspace.vue`、`frontend/src/components/SettingsWorkspace.vue`、`frontend/src/components/SidebarNav.vue`、`frontend/src/views/HomeView.vue`
  - 文档：`docs/modules.yaml`

## 2. 方案选型（Plan）
- **采用方案**：沿用模块化单体结构，在 `backend/learning/` 落地学习领域模型与服务，`memories` 落入 `backend/agent/models.py`；学习计划直接基于 `HybridRetriever` 命中的真实片段生成知识点与复习卡片（绑定 `source_chunk_id`），掌握度仅随复习答题结果变化。
- **备选方案与取舍**：引入外部调度器做间隔重复推送会增加常驻进程复杂度，当前采用请求时按 `next_review_at` 排序与更新即可满足桌面端复习闭环。
- **安全与权限影响**：记忆与学习数据均受 `knowledge_base_id` 作用域限制，不改变外部传输或密钥边界。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：新增 `MemoryRecord`、`LearningPlan`/`LearningItem`/`ReviewCard` 模型，更新 `migrations/env.py` 并生成 Alembic 迁移，更新 `docs/modules.yaml`。
- [ ] 步骤 2：实现 `backend/learning/service.py`、`/api/v1/memories` 与 `/api/v1/learning/*` 路由，在 `runtime.py` 注入启用记忆，补充 `test_learning_and_memory.py`。
- [ ] 步骤 3：实现 `LearningWorkspace.vue`、`SettingsWorkspace.vue` 记忆管理卡片及侧边栏入口。
- [ ] 验收 1：`uv run pytest -q` 全绿通过。
- [ ] 验收 2：`cd frontend && npm run build` 与 `sh scripts/check-agent-docs.sh` 全绿通过，并提交推送。
