# AI 安全闭环 5 招与 OWASP Agentic / MCP 防护规范

融合单人驾驭百万行代码的 **安全闭环 5 招**、Linux Foundation **`agents.md` 开放标准** 以及 **OWASP Agentic / MCP Top 10** 防护实践，把安全从“靠模型自觉”升级为“确定性代码与流水线硬约束”。

---

## 第 1 招：限死 21 行与渐进式披露（Instruction Budget）

- **痛点**：常驻指令越写越成“泥球（Ball of Mud）”，不仅浪费上下文窗口、降低关键禁令遵循率，还会被部分工具的字节上限静默截断。
- **落地标准**：
  1. **根目录 `AGENTS.md` 严格 ≤ 21 行**，并遵守 **`Commands First`（命令置顶）** 与 **`Actionable over Descriptive`（只写静态分析看不出的仓库硬约束，不写“代码要整洁”等正确的废话，不重复 ESLint/Ruff 已自动接管的格式规则）**。
  2. **多 Agent 零漂移单真值源（SSOT）**：以根目录 `AGENTS.md` 为唯一真值，`CLAUDE.md` 使用 `@AGENTS.md` 引用（比软链更安全，兼容 Windows Git 与编辑器原子保存），Cursor 使用 `.cursor/rules/00-constitution.mdc`，GitHub Copilot 使用 `.github/copilot-instructions.md` 统一指向 `AGENTS.md`。
  3. **Monorepo 就近覆盖**：超大型多包仓库可在子包放置局部 `apps/<pkg>/AGENTS.md`（同样 ≤ 21 行），只写该子包专属命令与差异边界。
  4. **CI 硬门禁**：在提交前与 CI 中运行 `sh scripts/check-agent-docs.sh`，超 21 行直接报错阻断。

---

## 第 2 招：地图 + 档案 —— `modules.yaml` + `ADR` + `PITFALLS.md` 防乱改

- **落地标准**：
  1. **模块职责地图（`docs/modules.yaml`）**：声明每个核心目录的**唯一职责、公开入口、禁止反向依赖（`forbidden_imports`）、核心不变量与验证命令**。改代码前必查，新增顶层模块必更。
  2. **架构决策记录（`docs/adr/NNNN-*.md`）**：凡是“为什么选方案 A 放弃常规方案 B”的设计取舍，用 15 行以内的 ADR 固化，阻止后续 Agent 把深思熟虑的方案“优化”回老坑。
  3. **项目踩坑库（`docs/PITFALLS.md`）**：排障超过 15 分钟的框架/平台反直觉陷阱，必须记录“原因 + ❌ 错误写法 + ✅ 正确写法”。

---

## 第 3 招：单向门卡点 + 独立策略执行点（PEP）

结合 `agents.md` 的 **`Always / Ask First / Never` 三层边界** 与可逆性原则划分工具/代码权限：

| 风险等级 | 边界分类 | 典型操作 | 确定性门禁策略 |
| :--- | :--- | :--- | :--- |
| **L0 只读（双向门）** | `Always Allowed` | 工作区内读文件、代码搜索、只读测试与静态检查 | **自动放行** |
| **L1 受控可逆（半双向门）** | `Session Scoped` | 隔离工作区写代码、同一受控文档域名连续只读抓取 | **首次确认后绑定同会话（`thread_id`）或同域名放行** |
| **L2 单向门（不可逆高危）** | `Ask First` | 安装新依赖、计费/配额、密钥读写、删文件/删表删字段、外部写请求（Webhook/发通知/提 PR）、改 CI/鉴权 | **强制逐次人工审批**（展示结构化参数与 Diff，支持人工改参后放行） |
| **红线禁区 / 未登记工具** | `Never / Default Deny` | `git push --force` 主干、硬编码密钥、未在风险表登记的新工具 | **程序层直接拒绝（Default Deny）** |

- **OWASP 核心防线 —— 独立策略执行点（Isolated PEP）**：
  - 权限与路径校验**必须在 LLM 上下文循环之外的确定性宿主代码中执行**，直接拦截并校验**结构化工具调用载荷（`tool_name + arguments + realpath/origin`）**，绝不能只审查模型的聊天回复文本（防止模型嘴上说“已拒绝”后台却发出了恶意工具调用）。

---

## 第 4 招：锁爆炸半径 + MCP 工具投毒防护（OWASP MCP03）

1. **生产密钥零落盘**：真实凭据一律存入操作系统钥匙串（macOS Keychain / Secret Manager）或受控环境变量，配置文件只允许 `${ENV_VAR}` 占位引用；日志、导出、错误栈与云端 Tracing 默认做彻底替换脱敏（`redact`，不保留末尾明文字符）。
2. **工作区物理沙箱与隔离实测**：文件读写强制 `realpath` 边界校验，支持配置**禁止访问路径**（如 `secrets/`、状态数据库原文件）与**只读路径**（如 `vendor/`、历史归档）；桌面端/Agent 真机测试必须在**专用隔离测试目录**或独立 Git Worktree 副本中运行。
3. **防御提示词注入与 MCP 工具投毒（Tool Poisoning & Rug-Pull）**：
   - 普通文件、网页内容、第三方接口返回值一律作为**纯数据**处理，严禁拼入高权限 System Prompt。
   - 接入外部 MCP Server 时，必须净化其工具描述与参数 Schema 中的伪造系统覆盖标签（如 `<IMPORTANT>`、`<SYSTEM>`），锁定受信任版本/来源，且**外部 MCP 工具默认按高风险逐次审批**。
4. **写前基线快照与跨盘独立灾备**：批量改动或清理前自动记录基线快照支持一键回滚；持久化状态库提供**在线热备份**与**跨目录/跨盘独立灾备**。

---

## 第 5 招：每日吐槽单（摩擦驱动的自进化闭环）

- 每次任务收尾按 `docs/04-DELIVERY-AND-RETRO.md` 追问 Agent：**“本轮哪一步试错了 ≥ 2 次？怎么改仓库能让下次一次过？”**
- 禁止把零碎纠错无脑追加到根目录 `AGENTS.md`；应优先转化为：**更精准的报错提示、启动期自检断言、`scripts/` 检查脚本**，或追加到 `docs/PITFALLS.md`。
