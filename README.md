# zhiku-agent

个人知识库 Agent：文档导入 → 解析分块 → 向量索引 → 检索问答 → 深度研究，本地优先、全程可溯源。

完整产品需求见 [docs/](docs/)（00 为总纲，01～19 为模块明细）。

## 工程结构

```
zhiku-agent/
├── AGENTS.md        # 项目工作手册（约定）
├── docs/            # PRD 模块文档（00-19）
├── backend/         # Python 模块化单体（FastAPI + SQLAlchemy + SQLite）
│   ├── api/         # REST/SSE 接口（M-19）
│   ├── agent/       # Agent 核心/规划/中间件/上下文/记忆（M-07/08/10/13）
│   ├── knowledge/   # 知识库业务（M-01）
│   ├── ingestion/   # 采集（M-02）
│   ├── parsers/     # 解析（M-03）
│   ├── chunking/    # 分块（M-04）
│   ├── embedding/   # 向量（M-05）
│   ├── indexing/    # 索引（M-05）
│   ├── retrieval/   # 检索（M-06）
│   ├── reranking/   # 重排序（M-06）
│   ├── citations/   # 引用（M-09）
│   ├── notes/ graph/ learning/    # M-11/M-12
│   ├── tools/ runtime/            # M-07
│   ├── security/    # 安全权限（M-15）
│   ├── storage/     # 存储基座（M-19）
│   ├── observability/ evaluation/ # M-16/M-17
│   └── tests/       # 测试（M-17）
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
