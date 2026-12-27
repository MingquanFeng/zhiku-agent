# Spec-0002: 问答执行事件展示、取消交互与离线回答净化

## 1. 目标与非目标（Specify）
- **核心目标**：
  1. 修复 `LocalExtractiveLLMClient` 抽取证据时将提示词尾部指令拼入回答的缺陷，并补充单元测试锁死。
  2. 在前端问答界面对接 `GET /api/v1/runs/{id}/events` 与取消交互，支持展示检索/证据/引用执行步骤与中止等待中的请求。
- **明确不做（Non-Goals）**：暂不将 `POST /api/v1/runs` 改为后台异步队列模式，不新增独立设置页面或复杂研究计划编辑器。
- **影响面清单**：
  - 后端：`backend/core/llm.py`、`backend/tests/test_agent_qa.py`
  - 前端：`frontend/src/types/api.ts`、`frontend/src/services/api.ts`、`frontend/src/stores/app.ts`、`frontend/src/components/ChatWorkspace.vue`

## 2. 方案选型（Plan）
- **采用方案**：
  - 后端在 `LocalExtractiveLLMClient.chat` 抽取 `[n]` 证据块前截断 `\n\n请仅依据上述知识证据回答` 之后的内容。
  - 前端 `services/api.ts` 增加 `getRunEvents(runId)` 解析 SSE `data:` 行；`stores/app.ts` 为在途 `createRun` 绑定 `AbortController` 以支持前端一键「停止生成」，并在问答完成后拉取步骤事件供折叠查看。
- **备选方案与取舍**：重做后端为纯异步 Worker + WebSocket 改动面过大且偏离当前同步返回 `RunOut` 的接口契约，故复用现有 `/runs/{id}/events` SSE 端点。
- **安全与权限影响**：无新增依赖、无外部请求，不改变权限隔离边界。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：修复 `backend/core/llm.py` 尾部指令泄漏并在 `backend/tests/test_agent_qa.py` 补充回归断言。
- [ ] 步骤 2：在 `frontend/src/types/api.ts`、`services/api.ts`、`stores/app.ts`、`ChatWorkspace.vue` 增加执行事件展示与停止请求交互。
- [ ] 验收 1：`uv run pytest -q` 全绿通过。
- [ ] 验收 2：`cd frontend && npm run build` 与 `sh scripts/check-agent-docs.sh` 全绿通过。
