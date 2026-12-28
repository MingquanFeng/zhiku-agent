# Spec-0011: 检索精度阈值、标准 MCP Server 与安全多格式扩展

## 1. 目标与非目标（Specify）
- **核心目标**：
  1. **检索精度与模型接入**：为 `HybridRetriever` 增加向量相似度阈值（`vector_min_similarity`），修复少量文档库对无关问题不拒答的问题；在 `embedding.py` 增加 `OpenAICompatibleEmbedding`（兼容 OpenAI / Ollama `/v1/embeddings`）；让 `evaluation/runner.py` 将选定检索策略透传给 QA 评估。
  2. **标准 MCP Server（PRD 第 34 章）**：新增 `backend/mcp_server.py`（JSON-RPC 2.0 stdio），暴露 `search_knowledge`、`read_document`、`save_note`、`run_research` 4 个受 `allowed_kb_ids` 权限隔离的工具（工具描述经过净化无覆盖标签）。
  3. **多格式解析与安全专项回归**：在 `parsers.py` 新增 `.docx`（标准库 `zipfile` + `xml.etree.ElementTree`）与代码文件解析器（`.py/.ts/.js/.rs/.go/.java/.sql/.sh`）；新增 `KB-EVAL-020`（跨库权限隔离）与 `KB-EVAL-021`（恶意文档提示词注入防护）专项回归测试。
- **明确不做（Non-Goals）**：不引入重型第三方依赖（如 `python-docx`、`mcp` SDK），保持零新增依赖。
- **影响面清单**：
  - `backend/core/config.py`、`backend/knowledge/embedding.py`、`backend/knowledge/retrieval.py`、`backend/knowledge/parsers.py`
  - `backend/agent/runtime.py`、`backend/evaluation/runner.py`、`backend/mcp_server.py`（新增）
  - `backend/tests/test_evaluation.py`、`backend/tests/test_mcp_server.py`（新增）、`backend/tests/test_security_and_parsers.py`（新增）

## 2. 方案选型（Plan）
- **采用方案**：全部基于 Python 标准库与现有内部服务实现；`vector_min_similarity` 默认设为 `0.43`（高于正交向量的 `0.414`）；`.docx` 通过解压读取 `word/document.xml` 段落与标题样式提取结构。
- **备选方案与取舍**：引入 `python-docx` 与官方 `mcp` 包会增加构建体积与版本耦合，标准库方案轻便且可控。
- **安全与权限影响**：MCP Server 启动期绑定 `--allowed-kbs` 白名单，任何越权 `knowledge_base_id` 或文档访问直接拒绝并返回结构化错误。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：实现 `vector_min_similarity` 阈值、`OpenAICompatibleEmbedding`、`execute_qa_run` 策略透传及 `.docx`/代码解析器。
- [ ] 步骤 2：实现 `backend/mcp_server.py` 标准 MCP stdio 服务与工具描述净化校验。
- [ ] 步骤 3：编写 `test_mcp_server.py`、`test_security_and_parsers.py`（含 `KB-EVAL-020` / `021`），并强化 `test_evaluation.py` 少量文档库拒答断言。
- [ ] 验收 1：`uv run pytest -q`、`sh scripts/check-agent-docs.sh`、`cd frontend && npm run build` 全绿通过并提交推送。
