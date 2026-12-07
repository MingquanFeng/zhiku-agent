# 19 · API、数据库与工程结构

| 属性 | 内容 |
|---|---|
| 模块编号 | M-19 |
| 原文档章节 | 第 27、28、29 章 |
| 优先级 | P0（随各阶段功能同步建设） |
| 开发阶段 | 全程 |
| 模块职责 | REST API 设计、数据库表设计与一致性、模块化单体代码结构与核心抽象接口、架构约束 |
| 依赖模块 | 服务于所有模块 |
| 核心数据表 | 第 28.1 章全部 31 张表 |
| 相关 API | 第 27 章全部接口 |
| 架构约束 | UI 不直接访问向量数据库；业务逻辑不绑定单一模型供应商；本地服务默认不对外网开放 |

---

# 27. API 接口需求

## 27.1 接口设计原则

- 使用统一 API 版本。
- 使用明确的请求与响应结构。
- 支持参数校验。
- 长时间任务使用异步执行。
- 通过 SSE 返回执行事件。
- 本地服务默认不对外网开放。
- 所有知识操作必须校验作用范围。

## 27.2 知识库接口

| 方法 | 接口 | 功能 | 所属模块 |
|---|---|---|---|
| POST | /api/v1/knowledge-bases | 创建知识库 | M-01 |
| GET | /api/v1/knowledge-bases | 获取知识库列表 | M-01 |
| GET | /api/v1/knowledge-bases/{id} | 获取详情 | M-01 |
| PATCH | /api/v1/knowledge-bases/{id} | 更新知识库 | M-01 |
| DELETE | /api/v1/knowledge-bases/{id} | 删除知识库 | M-01 |
| POST | /api/v1/knowledge-bases/{id}/reindex | 重建索引 | M-05 |
| GET | /api/v1/knowledge-bases/{id}/stats | 获取统计信息 | M-01 |

## 27.3 文档接口

| 方法 | 接口 | 功能 | 所属模块 |
|---|---|---|---|
| POST | /api/v1/documents/import | 导入文档 | M-02 |
| GET | /api/v1/documents | 获取文档列表 | M-03 |
| GET | /api/v1/documents/{id} | 获取文档详情 | M-03 |
| GET | /api/v1/documents/{id}/outline | 获取目录 | M-03 |
| GET | /api/v1/documents/{id}/chunks | 获取知识片段 | M-04 |
| GET | /api/v1/documents/{id}/versions | 获取版本 | M-14 |
| POST | /api/v1/documents/{id}/reindex | 重新索引 | M-14 |
| DELETE | /api/v1/documents/{id} | 删除文档记录 | M-03 |

## 27.4 检索接口

| 方法 | 接口 | 功能 | 所属模块 |
|---|---|---|---|
| POST | /api/v1/retrieval/search | 执行知识检索 | M-06 |
| POST | /api/v1/retrieval/debug | 检索调试 | M-06 |
| GET | /api/v1/chunks/{id} | 获取知识片段 | M-04 |
| GET | /api/v1/citations/{id} | 获取引用详情 | M-09 |

## 27.5 Agent 接口

| 方法 | 接口 | 功能 | 所属模块 |
|---|---|---|---|
| POST | /api/v1/runs | 创建 Agent 任务 | M-07 |
| GET | /api/v1/runs/{id} | 获取任务状态 | M-07 |
| GET | /api/v1/runs/{id}/events | 获取事件流 | M-16 |
| POST | /api/v1/runs/{id}/cancel | 取消任务 | M-07 |
| POST | /api/v1/runs/{id}/resume | 恢复任务 | M-07 |
| POST | /api/v1/approvals/{id}/resolve | 提交审批 | M-15 |

## 27.6 其他接口

- 会话管理接口。（M-07）
- 知识笔记管理接口。（M-11）
- 标签管理接口。（M-11）
- 知识关联接口。（M-11）
- 学习计划接口。（M-12）
- 评估任务接口。（M-17）
- 模型配置接口。（M-05）
- 索引任务接口。（M-05）
- 系统健康检查接口。（M-14）

具体字段及错误码应在详细 API 设计文档中确定。

---

# 28. 数据库设计需求

## 28.1 核心数据表

| 数据表 | 职责 | 所属模块 |
|---|---|---|
| knowledge_bases | 知识库 | M-01 |
| documents | 文档基础信息 | M-03 |
| document_versions | 文档版本 | M-03/M-14 |
| document_sources | 文档来源 | M-02 |
| chunks | 知识片段 | M-04 |
| index_versions | 索引版本 | M-05 |
| embedding_records | 向量关联记录 | M-05 |
| ingestion_jobs | 导入任务 | M-02 |
| ingestion_job_items | 导入子任务 | M-02 |
| sessions | 会话 | M-07 |
| messages | 消息 | M-07 |
| runs | Agent 执行任务 | M-07 |
| research_tasks | 研究子任务 | M-08 |
| retrieval_records | 检索记录 | M-06/M-16 |
| citations | 引用记录 | M-09 |
| notes | 知识笔记 | M-11 |
| note_versions | 笔记版本 | M-11 |
| tags | 标签 | M-11 |
| document_tags | 文档标签关系 | M-11 |
| knowledge_nodes | 知识节点 | M-11 |
| knowledge_edges | 知识关系 | M-11 |
| memories | 用户记忆 | M-13 |
| learning_plans | 学习计划 | M-12 |
| learning_items | 学习知识点 | M-12 |
| review_cards | 复习卡片 | M-12 |
| review_records | 复习记录 | M-12 |
| approvals | 审批记录 | M-15 |
| model_calls | 模型调用记录 | M-16 |
| tool_calls | 工具调用记录 | M-16 |
| eval_cases | 评估用例 | M-17 |
| eval_runs | 评估记录 | M-17 |
| settings | 系统配置 | M-01 |

向量数据可以由独立的本地向量存储组件管理。

SQLite 保存业务数据及向量关联标识。

## 28.2 核心实体关系

- 一个知识库包含多个文档。
- 一个文档包含多个版本。
- 一个文档版本包含多个知识片段。
- 一个知识片段关联对应索引版本。
- 一个会话包含多个消息。
- 一个任务包含多次检索。
- 一个回答包含多个引用。
- 一个引用关联指定文档版本及知识片段。
- 一个知识笔记可以关联多个来源。
- 一个学习计划包含多个知识点。

## 28.3 数据一致性

系统需要处理 SQLite、全文索引、向量存储之间的一致性问题。

由于不同存储组件通常不共享同一个数据库事务，应通过任务状态、版本发布、失败补偿和一致性检查保证数据可靠。

## 28.4 数据管理

支持：

- 数据库迁移。
- 知识库备份。
- 索引备份。
- 数据恢复。
- 孤立数据清理。
- 历史版本清理。
- 缓存管理。
- 数据导出。

---

# 29. 项目代码结构

建议采用模块化单体架构，按需新增模块文件（不提前创建空壳目录）：

| 目录 | 职责 | 所属模块 |
|---|---|---|
| backend/api/ | API 入口与 REST/SSE 路由 | M-19 |
| backend/core/ | 统一配置（`config.py`）、存储与迁移（`db.py`、`migrations/`）；后续落位统一 LLM 网关/路由（`llm.py`）、安全权限与可观测性 | M-15、M-16、M-19 |
| backend/knowledge/ | 核心知识库业务与 RAG 全链路（采集、解析、分块、向量、索引、检索、重排序、引用与维护） | M-01～06、M-09、M-14 |
| backend/agent/ | Knowledge Agent 核心；落地时按 `prompts/`、`tools.py`、`runtime.py`、`context.py`、`memory.py` 扁平组织 | M-07、M-08、M-10、M-13 |
| backend/notes/ | （按需建设）知识笔记、标签与知识图谱，独立于核心 RAG | M-11 |
| backend/learning/ | （按需建设）学习计划与复习辅助，独立于核心 RAG | M-12 |
| backend/evaluation/ | 评估系统（检索、回答与 Agent 回归评测） | M-17 |
| backend/tests/ | 自动化测试 | M-17 |
| frontend/src/views/ | 页面 | M-18 |
| frontend/src/components/ | 组件 | M-18 |
| frontend/src/stores/ | 状态管理 | M-18 |
| frontend/src/services/ | API 客户端 | M-18 |
| frontend/src/types/ | 类型定义 | M-18 |
| frontend/src-tauri/ | 桌面应用 | M-18 |
| docs/ | 项目文档 | 全部 |

## 29.1 核心抽象接口

建议定义：

- LLMClient（统一模型网关与成本路由）。
- DocumentParser。
- DocumentChunker。
- EmbeddingProvider。
- VectorStore。
- FullTextIndex。
- Retriever。
- Reranker。
- CitationResolver。
- KnowledgeRepository。
- ResearchPlanner。

不同实现通过统一接口接入。

## 29.2 架构约束

- UI 不直接访问向量数据库。
- Agent 不直接操作数据库内部结构。
- 文档解析器不负责 Agent 决策。
- 检索系统不负责生成最终答案。
- 引用系统不依赖模型虚构定位信息。
- 权限检查独立于提示词。
- 业务逻辑不绑定单一模型供应商。
