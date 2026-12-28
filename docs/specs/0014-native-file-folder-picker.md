# Spec-0014: 本地文件与目录原生选择器

## 1. 目标与非目标（Specify）
- **核心目标**：在「知识库管理 → 导入知识资料 → 本地路径」中新增「选择文件」与「选择目录」按钮，点击后弹出 macOS 原生 Finder 选择器并将选中路径填入输入框。
- **明确不做（Non-Goals）**：
  - 不新增第三方 Cargo / npm 依赖（直接复用 Tauri `invoke` + macOS 原生 `osascript`）。
  - 不改动后端 `/api/v1/documents/import` 接口契约（仍支持单个文件或文件夹路径）。
- **影响面清单**：
  - `frontend/src-tauri/src/lib.rs`
  - `frontend/src/components/KnowledgeWorkspace.vue`

## 2. 方案选型（Plan）
- **采用方案**：
  - 在 `lib.rs` 中新增 Tauri Command `pick_local_path(directory: bool) -> Result<Option<String>, String>`：在 macOS 下通过 `osascript` 调用原生 `choose folder` / `choose file` 返回 POSIX 绝对路径（用户取消时返回 `Ok(None)`）。
  - 在 `KnowledgeWorkspace.vue` 的路径输入框旁增加「选择文件」与「选择目录」按钮（36px 等高，严格遵守 4px 间距 Token 与窄屏自适应），调用 `@tauri-apps/api/core` 的 `invoke("pick_local_path", { directory })` 填入 `filePath`。
- **备选方案与取舍**：
  - 放弃引入 `tauri-plugin-dialog` 与 `@tauri-apps/plugin-dialog`，避免新增前后端依赖与能力配置复杂度（Ponytail 最小完备原则）。
- **安全与权限影响**：无新增外部权限或网络请求；仅读取用户主动选择的本地路径字符串。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [x] 步骤 1：编写 Spec-0014
- [ ] 步骤 2：在 `lib.rs` 实现 `pick_local_path` 并注册 `invoke_handler`
- [ ] 步骤 3：更新 `KnowledgeWorkspace.vue` 界面与样式
- [ ] 验收 1：`cd frontend && npm run build:app` 构建并自动覆盖 `~/Desktop/Zhiku.app` 成功
- [ ] 验收 2：`sh scripts/check-agent-docs.sh` 文档门禁通过
