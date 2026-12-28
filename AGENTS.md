# AGENTS.md — zhiku-agent AI 研发总路标（严格 ≤ 21 行）

## 1. 必跑门禁（Commands First）
- 路标自检：`sh scripts/check-agent-docs.sh` | 后端单测：`uv run pytest -q`
- 数据库迁移：`uv run alembic upgrade head` | 前端构建：`cd frontend && npm run build`
- 桌面打包：`cd frontend && npm run build:app`（构建 `.app` 并自动覆盖 `~/Desktop/Zhiku.app`）

## 2. 行为边界（Always / Ask First / Never）
- **Always**：动手前先读 `docs/modules.yaml`、`docs/PITFALLS.md` 与对应 `docs/prd/`；≥3 文件改动先按 `docs/specs/` 写简版 Spec；遵循最小完备改动（Ponytail）；拦截工具必补回执防 400；UI 严守 4px 递减档位、亲密性分组与可见边缘核算；任务结束按 `docs/04-DELIVERY-AND-RETRO.md` 汇报并复盘卡壳点。
- **Ask First（单向门人工批）**：新增重型第三方依赖、更换核心库/向量存储、破坏性数据迁移/删字段、外部云端服务与计费、密钥读写、外部发送本地知识、修改 CI 或安全权限配置。
- **Never**：UI 直连向量库；Agent 直操作数据库内部表；本地服务默认向公网开放；硬编码真实密钥；未经授权改删用户原始资料；删测试/弱化断言/降评估标准过关；未跑验证报完成（必标 `[未验证提醒]`）；UI 写内联间距 style 或用 Emoji 充当结构图标。

## 3. 渐进式披露索引（按需定向读取，禁止把细则堆回本文件）
- 安全闭环与 OWASP/MCP 防护：`docs/01-AI-SAFETY-LOOP.md`
- 规格驱动（SDD）、十大工程防线与 Agent 规范：`docs/02-ENGINEERING-GUARDRAILS.md`
- UI 视觉与三条间距铁律：`docs/03-UI-DESIGN-SPEC.md` | 交付与吐槽单：`docs/04-DELIVERY-AND-RETRO.md`
- 模块地图：`docs/modules.yaml` | PRD 需求：`docs/prd/` | 架构决策：`docs/adr/` | 规格模板：`docs/specs/` | 踩坑库：`docs/PITFALLS.md`
