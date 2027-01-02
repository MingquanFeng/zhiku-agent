use std::fs::OpenOptions;
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;
use tauri::{Manager, RunEvent};

struct BackendChild(Mutex<Option<Child>>);

fn backend_port_open() -> bool {
    let addr: SocketAddr = "127.0.0.1:8000".parse().expect("valid loopback addr");
    TcpStream::connect_timeout(&addr, Duration::from_millis(200)).is_ok()
}

fn resolve_project_root(app: &tauri::AppHandle) -> Option<PathBuf> {
    if let Ok(explicit) = std::env::var("ZHIKU_BACKEND_ROOT") {
        let p = PathBuf::from(explicit);
        if p.join("backend").is_dir() {
            return Some(p);
        }
    }
    if let Ok(res_dir) = app.path().resource_dir() {
        if res_dir.join("backend").is_dir() {
            return Some(res_dir);
        }
    }
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    manifest_dir.parent()?.parent().map(PathBuf::from)
}

fn resolve_python(project_root: &PathBuf) -> PathBuf {
    let venv_py = project_root.join(".venv").join("bin").join("python");
    if venv_py.exists() {
        return venv_py;
    }
    PathBuf::from("python3")
}

fn spawn_local_backend(app: &tauri::AppHandle) -> Option<Child> {
    if backend_port_open() {
        return None;
    }
    let project_root = resolve_project_root(app)?;
    if !project_root.join("backend").is_dir() {
        return None;
    }

    let app_data = app
        .path()
        .app_data_dir()
        .unwrap_or_else(|_| project_root.join("data"));
    let data_dir = app_data.join("data");
    let _ = std::fs::create_dir_all(&data_dir);
    let db_path = app_data.join("zhiku.db");
    let db_url = format!("sqlite:///{}", db_path.to_string_lossy());
    let data_dir_str = data_dir.to_string_lossy().to_string();
    let log_path = app_data.join("backend.log");

    let python = resolve_python(&project_root);
    let venv_dir = project_root.join(".venv");

    if let Ok(log_file) = OpenOptions::new().create(true).append(true).open(&log_path) {
        let log_err = log_file.try_clone().unwrap_or_else(|_| {
            OpenOptions::new().create(true).append(true).open(&log_path).expect("log file")
        });
        let _ = Command::new(&python)
            .args(["-m", "alembic", "upgrade", "head"])
            .current_dir(&project_root)
            .env("VIRTUAL_ENV", &venv_dir)
            .env("ZHIKU_DATABASE_URL", &db_url)
            .env("ZHIKU_DATA_DIR", &data_dir_str)
            .stdout(Stdio::from(log_file))
            .stderr(Stdio::from(log_err))
            .status();
    }

    let stdout = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .map(Stdio::from)
        .unwrap_or_else(|_| Stdio::null());
    let stderr = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .map(Stdio::from)
        .unwrap_or_else(|_| Stdio::null());

    Command::new(&python)
        .args([
            "-m",
            "uvicorn",
            "backend.api.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ])
        .current_dir(&project_root)
        .env("VIRTUAL_ENV", &venv_dir)
        .env("ZHIKU_DATABASE_URL", &db_url)
        .env("ZHIKU_DATA_DIR", &data_dir_str)
        .stdout(stdout)
        .stderr(stderr)
        .spawn()
        .ok()
}

fn stop_backend(state: &BackendChild) {
    if let Ok(mut guard) = state.0.lock() {
        if let Some(mut child) = guard.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

#[tauri::command]
async fn pick_local_path(directory: bool) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        #[cfg(target_os = "macos")]
        {
            let script = if directory {
                r#"POSIX path of (choose folder with prompt "选择要导入的知识库目录")"#
            } else {
                r#"POSIX path of (choose file with prompt "选择要导入的知识库文件")"#
            };
            let output = Command::new("osascript")
                .args(["-e", script])
                .output()
                .map_err(|e| format!("无法启动系统文件选择器: {e}"))?;
            if output.status.success() {
                let raw = String::from_utf8_lossy(&output.stdout);
                let trimmed = raw.trim_end_matches(&['\n', '\r'][..]);
                let normalized = if directory && trimmed.len() > 1 {
                    trimmed.trim_end_matches('/')
                } else {
                    trimmed
                };
                if normalized.is_empty() {
                    return Ok(None);
                }
                return Ok(Some(normalized.to_string()));
            }
            let stderr = String::from_utf8_lossy(&output.stderr);
            if stderr.contains("-128") || stderr.contains("User canceled") {
                return Ok(None);
            }
            Err(stderr.trim().to_string())
        }
        #[cfg(not(target_os = "macos"))]
        {
            let _ = directory;
            Err("当前平台暂不支持原生选择器，请手动输入绝对路径".to_string())
        }
    })
    .await
    .map_err(|e| format!("选择器任务异常: {e}"))?
}

#[tauri::command]
async fn save_markdown_native(default_name: String, content: String) -> Result<bool, String> {
    tauri::async_runtime::spawn_blocking(move || {
        #[cfg(target_os = "macos")]
        {
            let safe_name = default_name.replace('"', "_");
            let script = format!(
                r#"POSIX path of (choose file name with prompt "导出 Markdown 文件" default name "{safe_name}")"#
            );
            let output = Command::new("osascript")
                .args(["-e", &script])
                .output()
                .map_err(|e| format!("无法打开原生保存对话框: {e}"))?;
            if !output.status.success() {
                let stderr = String::from_utf8_lossy(&output.stderr);
                if stderr.contains("-128") || stderr.contains("User canceled") {
                    return Ok(false);
                }
                return Err(stderr.trim().to_string());
            }
            let raw = String::from_utf8_lossy(&output.stdout);
            let target = raw.trim_end_matches(&['\n', '\r'][..]);
            if target.is_empty() {
                return Ok(false);
            }
            std::fs::write(target, content.as_bytes())
                .map_err(|e| format!("写入文件失败: {e}"))?;
            Ok(true)
        }
        #[cfg(not(target_os = "macos"))]
        {
            let _ = (default_name, content);
            Err("non-macos fallback".to_string())
        }
    })
    .await
    .map_err(|e| format!("保存任务异常: {e}"))?
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![pick_local_path, save_markdown_native])
        .manage(BackendChild(Mutex::new(None)))
        .setup(|app| {
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                loop {
                    if !backend_port_open() {
                        let child = spawn_local_backend(&handle);
                        if let Ok(mut guard) = handle.state::<BackendChild>().0.lock() {
                            *guard = child;
                        }
                    }
                    std::thread::sleep(Duration::from_secs(12));
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit | RunEvent::ExitRequested { .. }) {
            let state = app_handle.state::<BackendChild>();
            stop_backend(&state);
        }
    });
}
