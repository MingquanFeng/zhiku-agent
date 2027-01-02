# Spec 0019：第三阶段进阶能力（格式扩展、增量同步、图谱画布、导出与备份恢复）

## 1. 目标与边界
在不引入重型第三方依赖、不破坏现有数据库 Schema 的前提下，补齐知库桌面端 3 项高价值进阶能力：
1. **格式扩展与本地文件夹增量同步**：新增 `.epub`、`.pptx` 及扩展代码格式解析；支持为知识库绑定本地文件夹并一键增量扫描同步（按 `content_hash` 自动跳过未变更文件）。
2. **知识图谱交互画布**：将知识笔记页的文本图谱升级为原生 SVG 交互画布，支持缩放、拖拽、节点详情高亮与建议边确认，深浅双主题适配。
3. **Markdown 导出与本地备份恢复**：问答回答与知识笔记一键导出 `.md`；系统设置支持 SQLite 在线热备份、备份列表与带恢复前快照校验的安全恢复。

## 2. 关键接口设计
- `GET /api/v1/knowledge-bases/{kb_id}/sync-folders` / `PUT /api/v1/knowledge-bases/{kb_id}/sync-folders` / `POST /api/v1/knowledge-bases/{kb_id}/sync`
- `GET /api/v1/settings/backups` / `POST /api/v1/settings/backups` / `POST /api/v1/settings/backups/restore`
- 前端组件：`KnowledgeGraphCanvas.vue`、`exportMd.ts`、`KnowledgeWorkspace.vue`（同步目录弹窗）、`NotesWorkspace.vue`（图谱画布 + 导出 MD）、`ChatWorkspace.vue`（导出 MD）、`SettingsWorkspace.vue`（备份与恢复）。

## 3. 安全与验收门禁
- 同步目录仅读取本地文件，严禁修改或删除用户原始文件；递归展开自动跳过 `.git`、`node_modules`、`.venv`、`__pycache__`、`dist`、`target`。
- 备份恢复严禁路径穿越（仅允许 `data_dir/backups/` 内合法文件名），恢复前校验 `PRAGMA integrity_check` 并先自动生成 `pre_restore_` 备份。
- 必跑：`uv run pytest -q`、`sh scripts/check-agent-docs.sh`、`cd frontend && npm run build`、`cd frontend && npm run build:app`。
