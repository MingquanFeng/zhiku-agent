# Spec-0010: Tauri 桌面端自动拉起与回收本地后端

## 1. 目标与非目标（Specify）
- **核心目标**：解决从桌面双击打开 `Zhiku.app` 时因未手动启动后端而显示 `未连接` 的问题，实现桌面端启动自动检测端口/运行迁移/拉起后端、退出自动回收子进程，以及前端启动期自动重试连接。
- **明确不做（Non-Goals）**：暂不打 PyInstaller 独立二进制 Sidecar（当前复用项目 `.venv` Python 解释器）。
- **影响面清单**：
  - 后端托管（Rust）：`frontend/src-tauri/src/lib.rs`
  - 前端：`frontend/src/stores/app.ts`

## 2. 方案选型（Plan）
- **采用方案**：在 `lib.rs` `.setup()` 中探测 `127.0.0.1:8000`；若未监听则使用编译期定位的项目根目录 `.venv/bin/python`，将数据库与文件目录指向 Tauri `app_data_dir()`（避免污染代码仓），先执行 `alembic upgrade head` 再后台拉起 `uvicorn`，并在 `RunEvent::Exit` 时 `kill() + wait()` 回收；`stores/app.ts` 的 `bootstrap()` 增加最多 12 次（间隔 400ms）健康检查重试。
- **备选方案与取舍**：直接依赖 Finder `PATH` 下的 `uv` 在 macOS GUI 启动时会因环境变量缺失失败，直接调用 `.venv/bin/python` 最稳定。
- **安全与权限影响**：后端仍仅监听 `127.0.0.1:8000`，数据存入系统应用数据目录。

## 3. 实施步骤与验收门禁（Tasks & Converge）
- [ ] 步骤 1：更新 `frontend/src-tauri/src/lib.rs` 实现端口探测、迁移、子进程托管与退出回收。
- [ ] 步骤 2：更新 `frontend/src/stores/app.ts` 实现启动期健康检查自动重试。
- [ ] 验收 1：`npm run build`、`uv run pytest -q`、`sh scripts/check-agent-docs.sh` 全绿。
- [ ] 验收 2：重新打包 `Zhiku.app` 部署至桌面并用 `cua-driver` 实测双击启动后自动变为 `本地在线`，关闭后进程干净回收。
