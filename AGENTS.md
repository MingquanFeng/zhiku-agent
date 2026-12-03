# AGENTS.md - zhiku-agent 工作手册

<!-- 工作手册：沉淀稳定的项目约定、文档结构规则和工作流偏好，不放临时事实，可随时更新。 -->

## 项目定位

zhiku-agent 是一个个人知识库 Agent 产品项目：本地优先的文档导入、解析分块、向量索引、检索问答与深度研究。仓库包含 PRD 文档（`docs/`）、后端单体（`backend/`）与 Tauri 桌面客户端（`frontend/`）。

## 目录结构

```
zhiku-agent/
├── AGENTS.md        # 本工作手册（项目约定）
├── README.md        # 快速开始与架构约束
├── pyproject.toml   # 后端 uv 工程（包名 zhiku-agent，Python >= 3.12）
├── docs/            # PRD 模块文档（00-19）
├── backend/         # Python 模块化单体（FastAPI + SQLAlchemy + SQLite）
│   ├── api/         # REST/SSE 接口（M-19）
│   ├── agent/       # Agent 核心/规划/中间件/上下文/记忆（M-07/08/10/13）
│   ├── knowledge/ ingestion/ parsers/ chunking/ embedding/ indexing/
│   ├── retrieval/ reranking/ citations/ notes/ graph/ learning/
│   ├── tools/ runtime/ security/ storage/
│   ├── observability/ evaluation/
│   └── tests/       # pytest 测试（M-17）
└── frontend/        # Tauri 2 + Vue 3 + Pinia + Vue Router（M-18）
    ├── src/views/ components/ stores/ services/ types/
    └── src-tauri/
```

## 文档约定

- **编号规则**：模块文档以两位数字编号（00-19）开头，后接中文模块名。00 为拆分总纲，其余为功能模块明细。
- **模块元信息**：每个模块文档开头使用属性表（模块编号、原文档章节、模块职责、说明），修改文档时保持该表与正文一致。
- **文档命名**：新增文档沿用 `NN-中文模块名.md` 格式，编号顺延，避免与现有编号冲突。
- **模块依赖主线**：02 采集导入 → 03 文档解析 → 04 清洗分块 → 05 Embedding 索引 → 06 检索重排序 → 10 上下文工程 → 07 Agent 核心 → 09 引用 → 08 深度研究；01 知识库管理与 15 安全权限贯穿全链路。修改涉及链路接口的内容时，需同步核对上下游文档。
- **优先级标注**：P0（MVP 必须）/ P1 / P2，开发阶段在 00 号文档总表中维护。

## 工作流约定

- 新增功能讨论或需求变更，先更新对应模块文档，再更新 00 号文档的拆分总表。
- 文档间交叉引用使用相对链接（如 `docs/06-知识检索与重排序.md`）。

## 代码约定

- **后端（Python + uv + FastAPI）**：
  - 后端工程位于仓库根 `pyproject.toml`，包为 `backend/`（模块化单体）；各模块目录与 PRD 29 章一一对应，新模块先在 PRD 中定义再放入代码。
  - 常用命令：`uv sync` 安装依赖；`uv run uvicorn backend.api.app:app --reload` 启动服务；`uv run pytest` 运行测试。
  - 业务数据与向量关联标识存 SQLite（`backend/storage/db.py` 统一提供 engine/Session/Base），向量数据由独立向量存储组件管理。
  - API 路径统一 `/api/v1/` 前缀，长时间任务异步执行并通过 SSE 返回事件。
  - 核心抽象接口（DocumentParser、EmbeddingProvider、VectorStore、Retriever 等，PRD 29.1）在不同实现间统一接入，业务逻辑不绑定单一模型供应商。
- **前端（Tauri 2 + Vue 3 + Pinia + Vue Router + TypeScript）**：
  - 常用命令：`cd frontend && npm install`；`npm run tauri dev` 开发；`npm run build` 构建 Web 产物（含 vue-tsc 类型检查）。
  - 页面放 `src/views/`，组件 `src/components/`，状态 `src/stores/`（Pinia），API 客户端 `src/services/`，类型 `src/types/`。
  - UI 一律通过 `src/services/` 调用后端 REST API，不直接访问向量数据库。
  - 路由组件使用静态 import（rolldown-vite 下动态 import `.vue` 解析失败）。
- **架构约束（PRD 29.2，必须遵守）**：UI 不直接访问向量数据库；Agent 不直接操作数据库内部结构；检索系统不负责生成最终答案；引用系统不依赖模型虚构定位；权限检查独立于提示词；本地服务默认不对外网开放。
