# Spec-0009: 阶段七——知识库评估系统完善（M-17）

## 1. 目标与非目标（Specify）
- **核心目标**：落地 `eval_cases` 与 `eval_runs` 数据表、离线确定性评估引擎（`Hit Rate@5`、`MRR`、`Citation Validity`、`Abstention Accuracy`、`Avg Latency`）及对比实验记录，并在桌面端「系统设置 -> 评估基准」提供一键初始化测试集与运行回归评估入口。
- **明确不做（Non-Goals）**：不依赖外部 LLM-as-a-Judge 云端评分（遵循 PRD 25.6 模型评估不得作为唯一质量依据），不新增重型第三方评估框架依赖。
- **影响面清单**：
  - 后端：`backend/evaluation/models.py`、`backend/evaluation/runner.py`、`backend/api/routes/evaluation.py`、`backend/api/app.py`、`backend/core/migrations/env.py` + Alembic 迁移、`backend/tests/test_evaluation.py`
  - 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/SettingsWorkspace.vue`
  - 文档：`docs/modules.yaml`

## 2. 方案选型（Plan）
- **采用方案**：在 `backend/evaluation/` 落库评估用例与运行记录，每次 `POST /api/v1/evaluations/run` 记录检索策略（`hybrid | keyword | vector`）、模型配置与分块策略快照，执行检索与问答闭环后计算可复现量化指标。
- **备选方案与取舍**：纯 CLI 脚本无法在桌面端查看或留存历史对比基线，数据库持久化 + REST 接口可同时服务 CLI 单测与桌面 UI。
- **安全与权限影响**：评估过程严格限定在指定 `knowledge_base_id` 范围内执行，不跨库读取。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：新增 `EvalCase`/`EvalRun` 模型、更新 `migrations/env.py` 并生成 Alembic 迁移，更新 `docs/modules.yaml`。
- [ ] 步骤 2：实现 `backend/evaluation/runner.py`、`backend/api/routes/evaluation.py` 并补充 `backend/tests/test_evaluation.py`。
- [ ] 步骤 3：在 `SettingsWorkspace.vue` 接入评估基准卡片（初始化测试集、选择策略运行评估、展示指标）。
- [ ] 验收 1：`uv run pytest -q` 全绿通过。
- [ ] 验收 2：`cd frontend && npm run build` 与 `sh scripts/check-agent-docs.sh` 全绿通过，并提交推送。
