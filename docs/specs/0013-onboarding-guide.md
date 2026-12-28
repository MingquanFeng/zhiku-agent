# Spec-0013: 应用内新手引导、错误横幅展示与用户操作手册

## 1. 目标与非目标（Specify）
- **核心目标**：
  1. 解决未选中/未创建知识库时在对话框输入内容“发送无反应且无任何提示”的问题。
  2. 在「智能问答」空状态与「知识库管理」未选库空状态提供结构化三步新手引导（创建知识库 → 导入书/资料 → 开始问答），支持一键直达操作。
  3. 在 `docs/USER_GUIDE.md` 提供完整的中文新手使用手册，详细说明知识库与书籍导入的具体操作。
- **明确不做（Non-Goals）**：
  - 不新增后端接口或数据库字段，完全基于前端既有 Pinia 状态（`knowledgeBases`、`selectedKb`、`errorBanner`）驱动。
  - 不做阻塞式全屏引导遮罩（Tour Modal），避免打断老用户工作流。
- **影响面清单**：
  - `frontend/src/stores/app.ts`
  - `frontend/src/views/HomeView.vue`
  - `frontend/src/components/SidebarNav.vue`
  - `frontend/src/components/ChatWorkspace.vue`
  - `frontend/src/components/KnowledgeWorkspace.vue`
  - `docs/USER_GUIDE.md`

## 2. 方案选型（Plan）
- **采用方案**：
  - 在 `app.ts` 中增加 `createKbTrigger` 计数器供引导按钮唤起左侧边栏新建知识库表单；在 `HomeView.vue` 顶部统一渲染可关闭的 `app.errorBanner`。
  - 在 `ChatWorkspace.vue` 中仅当 `app.selectedKb` 存在时才清空输入框并发送，未选库时保留用户输入并展示 `errorBanner` / 输入区提示；空对话区展示三步上手引导卡并实时标出每一步完成状态。
  - 在 `KnowledgeWorkspace.vue` 未选中知识库时展示空状态引导卡，提供一键新建知识库入口。
- **备选方案与取舍**：
  - 放弃引入第三方引导库（如 driver.js），避免增加包体积与维护成本（遵循 Ponytail 最小完备原则）。
- **安全与权限影响**：无（仅前端展示与既有接口调用）。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [x] 步骤 1：编写 Spec-0013
- [ ] 步骤 2：更新 `app.ts`、`HomeView.vue`、`SidebarNav.vue`、`ChatWorkspace.vue`、`KnowledgeWorkspace.vue`
- [ ] 步骤 3：编写 `docs/USER_GUIDE.md`
- [ ] 验收 1：`cd frontend && npm run build` 构建通过
- [ ] 验收 2：`sh scripts/check-agent-docs.sh` 文档门禁通过
- [ ] 验收 3：UI 严格遵守 `docs/03-UI-DESIGN-SPEC.md`（4px 间距 Token、无内联间距、无 Emoji 结构图标、深浅色适配）
