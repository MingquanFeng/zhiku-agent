# Spec 0020：知库全阶段旗舰演进（P0 真引擎 + P1 搜读写闭环 + P2 多模态与系统生态）

## 1. 目标与原则
一次性按序落地调研报告三大阶段能力，坚持**零破坏性数据库变更**（直接复用现有表预留 JSON/外键列与 `Setting` 键值存储，100% 兼容本机已有 `zhiku.db`）与**零重型第三方依赖**（依托标准 HTTP 协议、Python 标准库、macOS Vision/AVFoundation/Web Speech 与 Tauri Rust 原生能力）。

## 2. 三大阶段交付范围
### 阶段 1（P0 底层真引擎与止血）
- 修复 3 处潜伏断链：目录同步调用 `indexing.build_index` + 同路径文件变更自动升级文档版本 `v2`；前端同步目录选择器对齐 `pick_local_path`；`cancel_run` 协作式中断防状态覆盖。
- 跨格式标题树与真父子分块（Small-to-Big）：放开非 Markdown 标题树分块、Word 表格转 Markdown、代码按符号行号切块、真实绑定 `Chunk.parent_chunk_id`、索引仅编入当前版本叶子块。
- 真语义向量与重排 + 隐私锁：接入 OpenAI 兼容 / Ollama Embedding 与 Rerank API 动态配置、连通性测试、按 `(model, content_hash)` 增量向量缓存、中文词级增强 FTS5 + SQL Pre-filtering、单库 `local_only` 纯本地隐私锁。
- 自主 ReAct Agent：升级 `LLMClient` 支持原生 Function Calling（`tools`），开放 10+ 细粒度知识工具（列文档、读大纲、读章节、读父块、查图谱、查笔记等），支持多轮指代消解 Query Rewrite、LLM 深度研究子任务规划、冲突提示与引用语义忠实度核查。

### 阶段 2（P1 沉浸式「搜-读-写」桌面体验）
- 定向提问与标签：问答框支持 `@文档` 临时锁定单次提问文档范围；支持文档级标签管理与筛选。
- 内置原文/PDF 阅读器与跳页高亮：升级右侧溯源抽屉，支持完整文档章节/PDF 页码内嵌预览、点击引用自动滚动高亮（Scroll-to-Highlight）与一键调用系统默认应用打开本地原文件；支持文档版本 Unified Diff 对比与历史版本回滚。
- 双链笔记与 AI 辅助写作：支持 `[[Wiki双链]]` 解析跳转与反向链接（Backlinks）面板、左编右预分屏编辑器、笔记历史版本回滚、基于知识库检索的 AI 辅助续写/扩写。

### 阶段 3（P2 多模态、科学学习与 macOS 原生生态）
- 一键成果与播客：支持针对知识库/文档一键生成简报、FAQ、Mermaid 思维导图及双人对话播客脚本 + 原生语音朗读（Audio Overview）。
- LightRAG 级实体关系图谱与 FSRS 学习引擎：LLM 实体关系三元组抽取 + 弹簧力导向图谱画布（支持点击节点直接提问）；LLM 个性化课程/多元题型生成 + 主观题 AI 判卷点评 + FSRS v4.5 科学间隔重复调度 + 对话记忆自动提炼。
- 多模态采集与 macOS 原生集成：新增 `.xlsx`、`.csv`、`.html`、独立图片（`.png`/`.jpg`/`.webp` macOS Vision OCR）、音视频字幕/本地语音转录导入；支持网页正文一键剪藏；Tauri 端支持后台目录自动变更监听同步与 macOS 系统菜单/快捷键快速唤起。

## 3. 验收门禁
- `uv run pytest -q` 全绿、`sh scripts/check-agent-docs.sh` 通过、`cd frontend && npm run build` 与 `npm run build:app` 成功覆盖 `~/Desktop/Zhiku.app`。
