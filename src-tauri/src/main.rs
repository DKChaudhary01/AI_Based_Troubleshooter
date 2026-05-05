#![cfg_attr(all(not(debug_assertions), target_os = "windows"), windows_subsystem = "windows")]

use std::{
    fs,
    net::{SocketAddr, TcpStream},
    path::PathBuf,
    process::{Child, Command},
    sync::Mutex,
    thread,
    time::Duration,
};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

use reqwest::{header, Method};
use serde::{Deserialize, Serialize};
use tauri::{GlobalShortcutManager, Manager};

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x08000000;

struct BackendState(Mutex<Option<Child>>);
struct AppLock {
    path: PathBuf,
}

#[derive(Clone, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
struct ShortcutCapturePayload {
    data_url: String,
    mime_type: String,
    name: String,
    display_surface: String,
    note: String,
    requested_at: i64,
    window_title: Option<String>,
    process_id: Option<u32>,
    process_name: Option<String>,
    process_path: Option<String>,
    working_set_mb: Option<u32>,
    process_path_source: Option<String>,
}

#[derive(Clone, Serialize)]
struct ShortcutCaptureErrorPayload {
    message: String,
}

#[tauri::command]
fn get_native_info() -> serde_json::Value {
    serde_json::json!({
        "os": std::env::consts::OS,
        "arch": std::env::consts::ARCH,
        "family": std::env::consts::FAMILY,
    })
}

#[tauri::command]
async fn backend_request(
    path: String,
    method: Option<String>,
    body: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(30))
        .build()
        .map_err(|error| error.to_string())?;
    let method = method
        .unwrap_or_else(|| "GET".to_string())
        .parse::<Method>()
        .map_err(|error| error.to_string())?;
    let url = format!("http://127.0.0.1:8000{path}");

    let mut request = client.request(method, url);
    request = request.header(header::CONTENT_TYPE, "application/json");

    if let Some(payload) = body {
        request = request.json(&payload);
    }

    let response = request.send().await.map_err(|error| error.to_string())?;
    let status = response.status();
    let text = response.text().await.map_err(|error| error.to_string())?;

    let payload = if text.trim().is_empty() {
        serde_json::json!({})
    } else {
        serde_json::from_str::<serde_json::Value>(&text)
            .unwrap_or_else(|_| serde_json::json!({ "message": text }))
    };

    if !status.is_success() {
        let detail = payload
            .get("detail")
            .and_then(|value| value.as_str())
            .or_else(|| payload.get("message").and_then(|value| value.as_str()))
            .map(str::to_string)
            .unwrap_or_else(|| format!("HTTP {}", status.as_u16()));
        return Err(detail);
    }

    Ok(payload)
}

fn focus_main_window(app: &tauri::AppHandle) {
    if let Some(window) = app.get_window("main") {
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn app_lock_path() -> PathBuf {
    std::env::temp_dir().join("ctrl-you").join("ctrl-you-app.lock")
}

fn process_is_alive(pid: u32) -> bool {
    #[cfg(target_os = "windows")]
    {
        let output = Command::new("tasklist")
            .args(["/FI", &format!("PID eq {pid}")])
            .output();
        if let Ok(output) = output {
            let text = String::from_utf8_lossy(&output.stdout).to_lowercase();
            return text.contains(&pid.to_string()) && !text.contains("no tasks are running");
        }
        false
    }

    #[cfg(not(target_os = "windows"))]
    {
        let _ = pid;
        false
    }
}

fn kill_process_tree(pid: u32) {
    #[cfg(target_os = "windows")]
    {
        let _ = Command::new("taskkill")
            .args(["/PID", &pid.to_string(), "/F", "/T"])
            .creation_flags(CREATE_NO_WINDOW)
            .output();
    }

    #[cfg(not(target_os = "windows"))]
    {
        let _ = pid;
    }
}

fn ask_restart_existing_instance(pid: u32) -> bool {
    #[cfg(target_os = "windows")]
    {
        let script = format!(
            "Add-Type -AssemblyName PresentationFramework; \
             $message = \"CTRL+YOU is already running.`n`nChoose Yes to close the old app and start a fresh one.`nChoose No to keep the existing app.\"; \
             [System.Windows.MessageBox]::Show($message, 'CTRL+YOU already running', 'YesNo', 'Warning')"
        );
        let output = Command::new("powershell.exe")
            .args(["-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", &script])
            .creation_flags(CREATE_NO_WINDOW)
            .output();
        if let Ok(output) = output {
            let answer = String::from_utf8_lossy(&output.stdout).trim().to_lowercase();
            return answer.contains("yes");
        }
        eprintln!("Could not show duplicate instance dialog for PID {pid}.");
        false
    }

    #[cfg(not(target_os = "windows"))]
    {
        let _ = pid;
        false
    }
}

fn acquire_app_lock_or_exit() -> Option<AppLock> {
    let lock_path = app_lock_path();
    if let Some(parent) = lock_path.parent() {
        if let Err(error) = fs::create_dir_all(parent) {
            eprintln!("Could not prepare app lock directory: {error}");
        }
    }

    if let Ok(existing) = fs::read_to_string(&lock_path) {
        if let Ok(existing_pid) = existing.trim().parse::<u32>() {
            if existing_pid != std::process::id() && process_is_alive(existing_pid) {
                if ask_restart_existing_instance(existing_pid) {
                    kill_process_tree(existing_pid);
                    thread::sleep(Duration::from_millis(900));
                } else {
                    std::process::exit(0);
                }
            }
        }
    }

    if let Err(error) = fs::write(&lock_path, std::process::id().to_string()) {
        eprintln!("Could not write CTRL+YOU app lock: {error}");
        return None;
    }

    Some(AppLock { path: lock_path })
}

fn ensure_capture_script_file() -> Result<PathBuf, String> {
    let script = include_str!("../scripts/capture-active-window.ps1");
    let script_dir = std::env::temp_dir().join("ctrl-you").join("shortcut-tools");
    fs::create_dir_all(&script_dir)
        .map_err(|error| format!("Could not prepare the active window capture helper folder: {error}"))?;

    let script_path = script_dir.join("capture-active-window.ps1");
    let needs_write = match fs::read_to_string(&script_path) {
        Ok(existing) => existing != script,
        Err(_) => true,
    };

    if needs_write {
        fs::write(&script_path, script).map_err(|error| {
            format!("Could not write the active window capture helper script: {error}")
        })?;
    }

    Ok(script_path)
}

fn capture_active_window() -> Result<ShortcutCapturePayload, String> {
    let script_path = ensure_capture_script_file()?;

    let mut command = Command::new("powershell.exe");
    command.args([
        "-NoLogo",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        script_path
            .to_str()
            .ok_or_else(|| "The active window capture helper path is invalid.".to_string())?,
    ]);

    #[cfg(target_os = "windows")]
    command.creation_flags(CREATE_NO_WINDOW);

    let output = command.output().map_err(|error| {
        format!("The active window capture helper could not start: {error}")
    })?;

    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
        let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
        let detail = if !stderr.is_empty() { stderr } else { stdout };
        return Err(if detail.is_empty() {
            "The active window screenshot could not be captured.".to_string()
        } else {
            detail
        });
    }

    let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
    if stdout.is_empty() {
        return Err("The active window capture helper returned no screenshot data.".to_string());
    }

    serde_json::from_str::<ShortcutCapturePayload>(&stdout).map_err(|error| {
        format!("The active window screenshot payload was invalid: {error}")
    })
}

fn backend_is_listening() -> bool {
    let address: SocketAddr = "127.0.0.1:8000".parse().unwrap();
    TcpStream::connect_timeout(&address, Duration::from_millis(350)).is_ok()
}

fn backend_binary_candidates(app: &tauri::AppHandle) -> Vec<PathBuf> {
    let mut candidates = Vec::new();

    if let Ok(current_exe) = std::env::current_exe() {
        if let Some(dir) = current_exe.parent() {
            candidates.push(dir.join("ctrl-you-backend.exe"));
            candidates.push(dir.join("resources").join("ctrl-you-backend.exe"));
        }
    }

    if let Some(path) = app.path_resolver().resolve_resource("ctrl-you-backend.exe") {
        candidates.push(path);
    }
    if let Some(path) = app
        .path_resolver()
        .resolve_resource("backend-dist/ctrl-you-backend.exe")
    {
        candidates.push(path);
    }

    candidates
}

fn start_packaged_backend(app: &tauri::AppHandle) -> Option<Child> {
    if cfg!(debug_assertions) || backend_is_listening() {
        return None;
    }

    let backend_binary = backend_binary_candidates(app)
        .into_iter()
        .find(|path| path.exists())?;

    let mut command = Command::new(&backend_binary);
    if let Some(dir) = backend_binary.parent() {
        command.current_dir(dir);
    }
    let runtime_temp_dir = backend_binary
        .parent()
        .map(|dir| dir.join(".ctrl-you-runtime"))
        .filter(|path| fs::create_dir_all(path).is_ok());
    command
        .env("CTRL_YOU_PACKAGED", "1")
        .env("CTRL_YOU_BACKEND_PORT", "8000");
    if let Some(temp_dir) = runtime_temp_dir {
        command
            .env("TEMP", &temp_dir)
            .env("TMP", &temp_dir)
            .env("TMPDIR", &temp_dir);
    }

    #[cfg(target_os = "windows")]
    command.creation_flags(CREATE_NO_WINDOW);

    match command.spawn() {
        Ok(child) => Some(child),
        Err(error) => {
            eprintln!("Failed to launch packaged backend: {error}");
            None
        }
    }
}

fn stop_packaged_backend(app: &tauri::AppHandle) {
    let state = app.state::<BackendState>();
    let child = {
        let mut guard = state.0.lock().unwrap();
        guard.take()
    };
    if let Some(mut child) = child {
        let _ = child.kill();
        let _ = child.wait();
    }
}

fn release_app_lock(app: &tauri::AppHandle) {
    if let Some(lock) = app.try_state::<AppLock>() {
        let should_remove = fs::read_to_string(&lock.path)
            .map(|pid| pid.trim() == std::process::id().to_string())
            .unwrap_or(false);
        if should_remove {
            let _ = fs::remove_file(&lock.path);
        }
    }
}

#[tauri::command]
fn restart_app(app: tauri::AppHandle) -> Result<(), String> {
    let exe_path = std::env::current_exe()
        .map_err(|error| format!("Could not resolve current app executable: {error}"))?;
    Command::new(exe_path)
        .env("CTRL_YOU_RESTARTED", "1")
        .spawn()
        .map_err(|error| format!("Could not start the fresh CTRL+YOU process: {error}"))?;
    app.exit(0);
    Ok(())
}

fn handle_capture_shortcut(app: tauri::AppHandle) {
    thread::spawn(move || match capture_active_window() {
        Ok(payload) => {
            focus_main_window(&app);
            if let Err(error) = app.emit_all("global-shortcut-capture", payload) {
                eprintln!("Failed to emit capture shortcut event: {error}");
            }
        }
        Err(message) => {
            focus_main_window(&app);
            let _ = app.emit_all(
                "global-shortcut-capture-error",
                ShortcutCaptureErrorPayload { message },
            );
        }
    });
}

fn main() {
    let app_lock = acquire_app_lock_or_exit();
    let app = tauri::Builder::default()
        .manage(BackendState(Mutex::new(None)))
        .manage(app_lock.unwrap_or_else(|| AppLock { path: app_lock_path() }))
        .setup(|app| {
            if let Some(child) = start_packaged_backend(&app.handle()) {
                let state = app.state::<BackendState>();
                *state.0.lock().unwrap() = Some(child);
            }

            let handle = app.handle();
            app.global_shortcut_manager()
                .register("Ctrl+U", move || {
                    handle_capture_shortcut(handle.clone());
                })
                .unwrap_or_else(|error| eprintln!("Shortcut registration error: {error}"));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![get_native_info, backend_request, restart_app])
        .build(tauri::generate_context!())
        .expect("error while running Ctrl + You");

    app.run(|app_handle, event| {
        if matches!(event, tauri::RunEvent::ExitRequested { .. } | tauri::RunEvent::Exit) {
            stop_packaged_backend(app_handle);
            release_app_lock(app_handle);
        }
    });
}
