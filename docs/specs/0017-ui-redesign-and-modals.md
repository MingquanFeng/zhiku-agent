# Spec 0017：知库桌面客户端 UI 重设计、六大侧边栏交互与统一弹窗体系

## 1. 背景与目标
- **背景**：当前前端在浅色/深色主题视觉层次、侧边栏交互精致度以及页面表单布局（新建知识库挤占侧栏、导入/创建表单常驻占据工作区半屏）上存在体验短板。
- **目标**：
  1. 确立调研驱动的日夜双主题设计系统：浅色模式采用「影青宣纸（纯净浅灰白基座 `#FAFAFA`/`#F4F5F4`/`#FFFFFF` + 低饱和影青绿 `#3D7A6C` 点睛）」，深色模式采用「深邃靛蓝夜幕（`#171A26` 侧栏 + `#0F121B` 主区 + 渐变靛紫指示器）」，两套模式视觉鲜明区分、对比度均满足 WCAG AA（`>= 4.5:1`）。
  2. 在 `SidebarNav.vue` 中完整落地 6 大侧边栏核心交互：滑动式选中指示器、平滑折叠（68px 图标态）、手风琴式子菜单、折叠态悬浮二级导航（Flyout）、边缘拖拽调宽（216px~360px，持久化）、知识库拖拽排序（持久化）。
  3. 抽出统一桌面级弹窗组件 `BaseModal.vue`（毛玻璃遮罩、180ms 缩放淡入、`Esc`/点遮罩关闭、右上角 64px 避让、严禁套娃），将所有发起型操作（新建/编辑/删除知识库、导入资料 3-Tab、健康检查报告、新建人工笔记、创建学习计划）收口到弹窗；保留右侧引用原文溯源抽屉与底部问答输入框。
  4. 严格遵守 `docs/03-UI-DESIGN-SPEC.md` 4px 递减标尺、零内联间距 style、零 Emoji 图标与 `rolldown-vite` 静态 import 约束。

## 2. 涉及文件范围
- `frontend/src/styles/tokens.css`：升级浅色（影青宣纸）与深色（深邃靛蓝夜幕）语义 Token、侧边栏/弹窗/浮层变量与阴影缓动曲线。
- `frontend/src/components/BaseModal.vue`（新增）：统一桌面级弹窗基座。
- `frontend/src/views/HomeView.vue`：接入自适应侧边栏宽度、顶部面包屑栏（当前视图、当前知识库胶囊、深浅主题切换、引用抽屉开关）与右侧可平滑收起抽屉。
- `frontend/src/components/SidebarNav.vue`：重构为 6 大交互侧边栏，新建知识库改走 `BaseModal`。
- `frontend/src/components/KnowledgeWorkspace.vue`：导入资料（3 Tab）、编辑/删除知识库、健康检查报告全部收口至 `BaseModal`，主视图聚焦文档列表与文档详情。
- `frontend/src/components/NotesWorkspace.vue`：新建人工笔记收口至 `BaseModal`，支持从侧边栏子菜单直达全部笔记/摘要/知识图谱。
- `frontend/src/components/LearningWorkspace.vue`：新建学习计划收口至 `BaseModal`，主视图聚焦计划进度与复习卡片。
- `frontend/src/components/ChatWorkspace.vue`、`SettingsWorkspace.vue`、`CitationDrawer.vue`：对齐新设计 Token 与视觉层次，保持原有业务能力与 IME 拦截零回归。

## 3. 验收标准
- `cd frontend && npm run build`（含 `vue-tsc --noEmit`）零错误通过。
- `sh scripts/check-agent-docs.sh` 通过。
- `uv run pytest -q` 后端全量测试保持通过。
- 无 Emoji 结构图标、无内联间距 `style`、无路由动态 `import()`、浅色与深色模式均可流畅切换且状态完整保留。
