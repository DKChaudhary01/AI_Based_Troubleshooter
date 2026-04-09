#![cfg_attr(all(not(debug_assertions), target_os = "windows"), windows_subsystem = "windows")]

use tauri::{CustomMenuItem, GlobalShortcutManager, Manager, SystemTray, SystemTrayEvent, SystemTrayMenu, SystemTrayMenuItem};

#[tauri::command]
fn get_native_info() -> serde_json::Value {
    serde_json::json!({
        "os": std::env::consts::OS,
        "arch": std::env::consts::ARCH,
        "family": std::env::consts::FAMILY,
    })
}

fn focus_main_window(app: &tauri::AppHandle) {
    if let Some(window) = app.get_window("main") {
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn main() {
    let tray_menu = SystemTrayMenu::new()
        .add_item(CustomMenuItem::new("open".to_string(), "Open Ctrl + You"))
        .add_native_item(SystemTrayMenuItem::Separator)
        .add_item(CustomMenuItem::new("quit".to_string(), "Quit"));

    let tray = SystemTray::new().with_menu(tray_menu);

    tauri::Builder::default()
        .system_tray(tray)
        .on_system_tray_event(|app, event| {
            if let SystemTrayEvent::MenuItemClick { id, .. } = event {
                match id.as_str() {
                    "open" => focus_main_window(app),
                    "quit" => std::process::exit(0),
                    _ => {}
                }
            }
        })
        .setup(|app| {
            let handle = app.handle();
            app.global_shortcut_manager()
                .register("Ctrl+U", move || {
                    focus_main_window(&handle);
                })
                .unwrap_or_else(|e| eprintln!("Shortcut registration error: {e}"));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![get_native_info])
        .run(tauri::generate_context!())
        .expect("error while running Ctrl + You");
}
