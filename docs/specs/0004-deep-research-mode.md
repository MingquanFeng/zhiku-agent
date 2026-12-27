# Spec-0004: Knowledge Agent 深度研究模式（M-08 `mode="research"`）

## 1. 目标与非目标（Specify）
- **核心目标**：打通 `POST /api/v1/runs` 的 `mode="research"` 分支，支持复杂问题的子任务拆分、多轮受控检索、跨文档证据去重与结构化研究报告生成（带真实引用溯源），并在前端问答区提供模式切换。
- **明确不做（Non-Goals）**：暂不新增独立 `research_tasks` 数据库表或接入外部联网搜索（严格遵守仅本地知识库约束），不新增独立页面路由。
- **影响面清单**：
  - 后端：`backend/agent/prompts.py`、`backend/agent/runtime.py`、`backend/core/llm.py`、`backend/tests/test_agent_qa.py`
  - 前端：`frontend/src/stores/app.ts`、`frontend/src/components/ChatWorkspace.vue`

## 2. 方案选型（Plan）
- **采用方案**：在 `execute_qa_run` 中根据 `mode == "research"` 走研究规划与多轮检索路径：按比较/并列连接词确定性拆分 2～3 个子问题（受 `max_steps` 硬上限约束），发射 `research.planned` 与 `research.subtask.completed` 事件，跨子任务去重证据后使用 `RESEARCH_SYSTEM_PROMPT` 生成结构化报告并校验引用。
- **备选方案与取舍**：先调一次 LLM 生成 JSON 计划再循环检索会增加一倍模型延迟且在离线模式下不透明，确定性拆分 + 现有 `events_log` 轨迹最简且可测。
- **安全与权限影响**：所有检索严格受 `allowed_kb_ids` 限制，不联网、不新增外部依赖。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：在 `backend/agent/prompts.py` 新增 `RESEARCH_SYSTEM_PROMPT`，在 `backend/core/llm.py` 支持研究报告结构化离线输出。
- [ ] 步骤 2：在 `backend/agent/runtime.py` 实现子问题拆分与 `mode="research"` 多轮检索编排，并在 `backend/tests/test_agent_qa.py` 补充端到端测试。
- [ ] 步骤 3：在 `frontend/src/stores/app.ts` 与 `ChatWorkspace.vue` 接入「快速问答 / 深度研究」切换。
- [ ] 验收 1：`uv run pytest -q` 全绿通过。
- [ ] 验收 2：`cd frontend && npm run build` 与 `sh scripts/check-agent-docs.sh` 全绿通过。
