# 项目关键 API 与运行时踩坑记录（PITFALLS）

> **维护规则**：凡在开发调试中遇到耗时 > 15 分钟的反直觉行为（框架陷阱、配置覆盖时序、打包态差异、WebView 兼容性等），必须在此追加一条简短记录，写明 **现象/原因 + ❌ 错误写法 + ✅ 正确写法**。Agent 修改相关模块前必须先扫读本文件。

---

## 示例条目格式（新项目按实际技术栈替换或追加）

1. **测试存储必须显式传内存实现，传 `None` 会连入真实本地数据库**
   - 原因：工厂函数默认 `store if store is not None else build_disk_store()`，测试漏传会污染真实数据并导致跨次测试偶发失败。
   - ❌ `app = build_app()`
   - ✅ `app = build_app(store=InMemoryStore())`

2. **输入框回车发送必须拦截中文输入法组合态（IME）**
   - 原因：macOS / Windows 中文输入法拼字按回车上屏时也会触发 `keydown(Enter)`，不拦截会直接把半截拼音发出去。
   - ❌ `if (e.key === "Enter" && !e.shiftKey) submit();`
   - ✅ `if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) submit();`

3. **打包态（Frozen）子进程严禁直接用 `sys.executable` 当作脚本解释器**
   - 原因：PyInstaller / Tauri Sidecar 冻结后 `sys.executable` 指向宿主应用二进制，拿来执行 `python -m venv` 会触发宿主无限递归自启。
   - ❌ `subprocess.run([sys.executable, "-m", "venv", target_dir])`
   - ✅ 先检测 `getattr(sys, "frozen", False)`，冻结态必须显式解析系统/受控 `python3` 路径。

4. **后端测试必须使用内存 SQLite + `StaticPool` 隔离，避免连接池重建丢表或污染磁盘库**
   - 原因：SQLite 内存数据库在普通连接池关闭连接后会销毁表结构；直接走默认磁盘路径则会污染本地持久化库。
   - ❌ `create_engine("sqlite:///:memory:")` 或测试直接复用默认本地数据库路径。
   - ✅ 使用 `create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)` 并通过 FastAPI `dependency_overrides` 注入（参见 `backend/tests/conftest.py`）。

5. **前端 `rolldown-vite` 约束下路由组件禁止使用动态 `import()` 懒加载**
   - 原因：当前前端构建链受 `rolldown-vite` 打包约束，路由表中的异步 `() => import(...)` 易导致分块解析或运行时异常。
   - ❌ `component: () => import('../views/HomeView.vue')`
   - ✅ 顶部静态 `import HomeView from '../views/HomeView.vue'` 后直接引用 `component: HomeView`。
