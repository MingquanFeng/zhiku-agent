# zhiku-agent

个人知识库 Agent：文档导入 → 解析分块 → 向量索引 → 检索问答 → 深度研究，本地优先、全程可溯源。

完整产品需求见 [docs/prd/](docs/prd/)（00 为总纲，01～19 为模块明细）；AI 研发规范与模块地图见 [AGENTS.md](AGENTS.md) 与 [docs/modules.yaml](docs/modules.yaml)。

## 工程结构

```
zhiku-agent/
├── AGENTS.md        # AI 研发总路标（<= 21 行，Commands First + 渐进式披露入口）
├── CLAUDE.md        # Claude Code 桥接入口（@AGENTS.md）
├── .cursor/         # Cursor 全局规则入口
├── .github/         # GitHub Copilot 规则入口
├── scripts/         # 研发门禁脚本（check-agent-docs.sh）
├── docs/            # 工程规范（01～04、modules.yaml、PITFALLS.md、adr/、specs/）
│   └── prd/         # PRD 模块文档（00-19）
├── backend/         # Python 模块化单体（FastAPI + SQLAlchemy + SQLite）
│   ├── api/         # REST/SSE 接口（M-19）
│   ├── core/        # 统一配置、存储迁移、LLM 网关、安全与可观测（M-15/M-16/M-19）
│   ├── knowledge/   # 知识库核心业务与 RAG 全链路（M-01～06/09/14）
│   ├── agent/       # Agent 核心（后续按 prompts/tools/runtime/context/memory 组织，M-07/08/10/13）
│   ├── evaluation/  # 评估系统（M-17）
│   └── tests/       # 测试（M-17）
│                    # M-11 笔记图谱、M-12 学习辅助落地时按需建同级包（notes/、learning/）
└── frontend/        # Tauri 2 + Vue 3 + Pinia + Vue Router 桌面客户端（M-18）
    ├── src/views/ components/ stores/ services/ types/
    └── src-tauri/
```

## 快速开始

### 后端

```bash
uv sync                 # 安装依赖（Python >= 3.12）
uv run uvicorn backend.api.app:app --reload   # 启动本地服务 http://127.0.0.1:8000
uv run pytest           # 运行测试
```

### 前端（桌面客户端）

```bash
cd frontend
npm install
npm run tauri dev       # 需要本机 Rust 工具链
npm run build           # 仅构建 Web 产物
```

## 架构约束（PRD 29.2）

- UI 不直接访问向量数据库。
- Agent 不直接操作数据库内部结构。
- 检索系统不负责生成最终答案。
- 权限检查独立于提示词。
- 业务逻辑不绑定单一模型供应商。
- 本地服务默认不对外网开放。
