from __future__ import annotations

import re
from typing import Any

ISSUE_PROFILES: dict[str, dict[str, Any]] = {
    "assistant_overview": {
        "language": "Windows",
        "severity": "info",
        "confidence": 82,
        "keywords": ["hello", "hi", "hey", "help", "what can you do", "who are you"],
        "explanation": (
            "Ctrl + You is a desktop troubleshooter for Windows setup, installation, repair, and performance tasks. "
            "It can inspect common issues, suggest the safest next step, and run approved actions only after you allow them."
        ),
        "fix": (
            "Ask in natural language. Examples: 'wifi connected but no internet', 'java is not recognized', "
            "'my pc is slow at startup', or 'a DLL is missing after installing a game'."
        ),
        "causes": [
            "You are exploring the assistant capabilities",
            "No specific error has been supplied yet",
        ],
        "action_ids": ["system.open_settings_home", "system.open_task_manager"],
    },
    "dll_runtime_missing": {
        "language": "Installer",
        "severity": "warning",
        "confidence": 91,
        "keywords": [
            "dll",
            "vcruntime",
            "msvcp",
            "0xc000007b",
            "side-by-side",
            "runtime",
            "visual c++",
            "entry point not found",
            "procedure entry point",
            "dynamic link library",
        ],
        "explanation": (
            "Windows is reporting a missing or incompatible runtime component. This usually means the app depends on "
            "Visual C++ or another shared runtime that is not installed correctly."
        ),
        "fix": (
            "Install the correct runtime, then relaunch the installer or app. If the problem continues, run a system file scan "
            "to repair broken Windows components."
        ),
        "causes": [
            "Microsoft Visual C++ Redistributable is missing or corrupted",
            "A 32-bit and 64-bit runtime mismatch exists",
            "Windows system files are damaged",
        ],
        "action_ids": ["install.vcpp_x64", "repair.sfc_scan", "repair.dism_scan"],
    },
    "network_connectivity": {
        "language": "Network",
        "severity": "warning",
        "confidence": 88,
        "keywords": ["no internet", "dns", "wifi", "network", "connected but no internet", "flush dns", "proxy"],
        "explanation": (
            "The network stack is reachable enough for Windows to show a connection, but DNS resolution, adapter settings, "
            "or Winsock state may be preventing real internet access."
        ),
        "fix": (
            "Start with DNS and Winsock repair steps, then reopen the relevant network settings page to verify the adapter and proxy state."
        ),
        "causes": [
            "Corrupted DNS cache or Winsock catalog",
            "Incorrect proxy or adapter configuration",
            "Router or ISP issue outside the PC",
        ],
        "action_ids": [
            "network.flush_dns",
            "network.reset_winsock",
            "network.open_status",
            "network.open_proxy_settings",
        ],
    },
    "configuration_path": {
        "language": "Configuration",
        "severity": "warning",
        "confidence": 89,
        "keywords": ["path", "environment variable", "not recognized", "javac", "java", "python", "sdk", "jdk", "adb"],
        "explanation": (
            "A command-line tool is installed or expected, but Windows cannot find it from the current environment. "
            "This usually means PATH or related environment variables are missing or outdated."
        ),
        "fix": (
            "Open the environment variable editor, confirm the tool install path, and restart the terminal or app after saving the change."
        ),
        "causes": [
            "PATH does not include the program's bin folder",
            "A terminal window is still using the old environment",
            "The SDK or runtime was installed to a different location",
        ],
        "action_ids": ["config.open_env_vars", "config.open_advanced_system_settings", "system.open_powershell"],
    },
    "installer_failure": {
        "language": "Installer",
        "severity": "warning",
        "confidence": 85,
        "keywords": ["installation failed", "setup failed", "installer", "msi", "cannot install", "winget", "package install"],
        "explanation": (
            "The install flow is failing before the application becomes usable. Installer failures are commonly caused by missing prerequisites, "
            "Windows component corruption, or permissions problems."
        ),
        "fix": (
            "Review the Windows Apps & Features view, check for pending updates, and repair Windows files if the same installer keeps failing."
        ),
        "causes": [
            "Required runtime or optional feature is missing",
            "Windows Update prerequisites are pending",
            "The installer needs elevated privileges or a cleaner environment",
        ],
        "action_ids": ["config.open_apps_features", "config.open_windows_update", "repair.sfc_scan", "repair.dism_scan"],
    },
    "performance_slow": {
        "language": "Performance",
        "severity": "info",
        "confidence": 84,
        "keywords": ["slow", "lag", "high cpu", "high ram", "startup", "freezing", "stutter", "pc is slow"],
        "explanation": (
            "The PC is showing a performance slowdown. Startup apps, background processes, limited storage, or a damaged system image can all contribute."
        ),
        "fix": (
            "Check Task Manager first, then review startup apps and storage cleanup before moving to heavier repair steps."
        ),
        "causes": [
            "Too many startup programs or background tasks",
            "High memory pressure or a CPU-heavy process",
            "Low free disk space causing system slowdowns",
        ],
        "action_ids": [
            "system.open_task_manager",
            "performance.open_startup_apps",
            "storage.disk_cleanup",
            "storage.open_storage_settings",
        ],
    },
    "storage_cleanup": {
        "language": "Storage",
        "severity": "info",
        "confidence": 83,
        "keywords": [
            "disk full",
            "storage full",
            "low disk",
            "low disk space",
            "not enough space",
            "out of space",
            "running out of space",
            "storage almost full",
            "disk space",
            "c drive full",
            "c drive is full",
            "local disk c",
            "system drive full",
            "temp files",
        ],
        "explanation": (
            "Windows is running low on local storage, which can block installers, updates, and general performance."
        ),
        "fix": (
            "Run cleanup utilities first, then review Storage settings to remove temporary files or move large content off the system drive."
        ),
        "causes": [
            "Temporary files or old installers are filling the drive",
            "Large apps or downloads are stored on the system partition",
            "Windows update cache has accumulated",
        ],
        "action_ids": ["storage.disk_cleanup", "storage.open_storage_settings", "config.open_apps_features"],
    },
    "driver_device": {
        "language": "Drivers",
        "severity": "warning",
        "confidence": 86,
        "keywords": ["driver", "device", "bluetooth", "gpu", "audio device", "not detected", "device manager"],
        "explanation": (
            "Windows may be missing a working device driver or the device configuration may need review in Device Manager."
        ),
        "fix": (
            "Open Device Manager and Windows Update to look for warning icons, disabled devices, or pending driver updates."
        ),
        "causes": [
            "A driver update is missing or failed",
            "The device was disabled or is reporting an error state",
            "Windows Update has a newer compatible package available",
        ],
        "action_ids": ["driver.scan_devices", "driver.start_windows_update_scan", "driver.install_windows_updates", "config.open_device_manager", "config.open_windows_update"],
    },
    "microphone_device": {
        "language": "Microphone",
        "severity": "warning",
        "confidence": 88,
        "keywords": [
            "microphone",
            "mic",
            "microphone not working",
            "mic not working",
            "microphone no working",
            "microphone permission denied",
            "voice input",
            "voice recognition",
            "speech recognition",
            "desktop apps access your microphone",
        ],
        "explanation": (
            "The microphone path is usually blocked by Windows privacy settings, a wrong default input device, or a driver state problem. "
            "Desktop apps may also use the global desktop microphone permission instead of showing up as individual app toggles."
        ),
        "fix": (
            "Open Microphone Privacy Settings first, make sure desktop apps can use the microphone, then review Sound input settings and re-scan the device if needed."
        ),
        "causes": [
            "Windows microphone privacy access is off for desktop apps",
            "The wrong recording device is selected in Sound settings",
            "The microphone driver or device state needs a refresh",
        ],
        "action_ids": ["privacy.open_microphone_settings", "audio.open_sound_settings", "driver.scan_devices", "config.open_device_manager", "driver.start_windows_update_scan"],
    },
    "camera_microphone": {
        "language": "Privacy",
        "severity": "warning",
        "confidence": 84,
        "keywords": ["camera", "microphone", "mic", "webcam", "cannot access camera", "permissions"],
        "explanation": (
            "The app may be blocked by Windows privacy settings, or the device is unavailable because the driver or permission state is incorrect."
        ),
        "fix": (
            "Open the relevant privacy settings page first, then check Device Manager if the device still does not appear."
        ),
        "causes": [
            "Windows privacy permission is disabled",
            "Another app is already using the device",
            "The camera or microphone driver is missing or disabled",
        ],
        "action_ids": ["privacy.enable_camera_access", "privacy.enable_microphone_access", "driver.scan_devices", "driver.start_windows_update_scan", "config.open_device_manager", "privacy.open_camera_settings", "privacy.open_microphone_settings"],
    },
    "ctrl_you_self_heal": {
        "language": "CTRL+YOU",
        "severity": "info",
        "confidence": 90,
        "keywords": [
            "ctrl + you",
            "ctrl+you",
            "assistant app",
            "api offline",
            "backend unavailable",
            "voice input denied",
            "microphone permission was denied",
            "ctrl you mic",
            "your mic",
            "your microphone",
        ],
        "explanation": (
            "This is a Ctrl + You self-repair issue rather than a general Windows problem. "
            "The fastest local recovery path is to re-check app permissions, desktop microphone access, and the selected input device."
        ),
        "fix": (
            "Use the self-heal actions first: open Microphone Privacy Settings, confirm desktop microphone access, then review Sound input settings and re-check the device state."
        ),
        "causes": [
            "Windows microphone privacy is blocking this desktop app",
            "The app can hear the keyboard shortcut flow but the microphone permission is still denied",
            "The selected Windows input device is wrong or unavailable",
        ],
        "action_ids": ["privacy.open_microphone_settings", "audio.open_sound_settings", "driver.scan_devices", "config.open_device_manager"],
    },
    "windows_repair": {
        "language": "Windows",
        "severity": "critical",
        "confidence": 87,
        "keywords": ["windows update", "corrupt files", "repair windows", "sfc", "dism", "system files"],
        "explanation": (
            "Windows may have a damaged component store or broken system files, which can surface as repeated install, update, or runtime failures."
        ),
        "fix": (
            "Start with SFC, then run DISM if corruption remains. After that, revisit Windows Update or the failing install flow."
        ),
        "causes": [
            "Windows component store corruption",
            "Interrupted updates or repair attempts",
            "System files replaced or damaged by third-party software",
        ],
        "action_ids": ["repair.sfc_scan", "repair.dism_scan", "config.open_windows_update"],
    },
    "desktop_controls": {
        "language": "Windows Control",
        "severity": "info",
        "confidence": 92,
        "keywords": ["volume", "brightness", "mute", "unmute", "open", "launch", "notepad", "calculator"],
        "explanation": (
            "This request is a direct desktop control task rather than a troubleshooting-only question. "
            "Ctrl + You can prepare a safe local action and only run it after your approval."
        ),
        "fix": (
            "Use the approved action card below to perform the requested control change, then tell the assistant if you want another adjustment."
        ),
        "causes": [
            "You want the assistant to directly operate a safe Windows control",
            "The action should be executed locally with explicit approval",
        ],
        "action_ids": ["audio.set_volume", "display.set_brightness", "app.open_known"],
    },
    "general_support": {
        "language": "Windows",
        "severity": "info",
        "confidence": 70,
        "keywords": [],
        "explanation": (
            "The request does not match a specific built-in troubleshooting profile yet. The safest next step is to capture the exact message or goal, "
            "then choose an approved action rather than guessing."
        ),
        "fix": (
            "Share the exact error text, what you were trying to install or change, and what happened before the issue started."
        ),
        "causes": [
            "The request is too broad or missing the exact error text",
            "The issue may require a combination of settings, logs, and repair steps",
        ],
        "action_ids": ["system.open_settings_home", "system.open_task_manager"],
    },
}


GREETING_TRIGGERS = (
    "hello",
    "hi",
    "hey",
    "good morning",
    "good evening",
    "what can you do",
    "who are you",
)

_WORD_CHARS = r"[a-z0-9+_]"


def _keyword_matches(normalized_text: str, keyword: str) -> bool:
    cleaned_keyword = str(keyword or "").strip().lower()
    if not cleaned_keyword:
        return False

    pattern_text = re.escape(cleaned_keyword).replace(r"\ ", r"\s+")
    pattern = re.compile(rf"(?<!{_WORD_CHARS}){pattern_text}(?!{_WORD_CHARS})", re.IGNORECASE)
    return bool(pattern.search(normalized_text))


def detect_issue_signature(text: str) -> str:
    normalized = (text or "").strip().lower()
    if not normalized:
        return "general_support"

    tokens = {token for token in normalized.replace("?", " ").replace(",", " ").split() if token}
    if len(normalized.split()) <= 10 and (
        "what can you do" in normalized
        or "who are you" in normalized
        or "good morning" in normalized
        or "good evening" in normalized
        or any(token in tokens for token in ("hello", "hi", "hey"))
    ):
        return "assistant_overview"

    best_signature = "general_support"
    best_score = 0

    for signature, profile in ISSUE_PROFILES.items():
        if signature in {"assistant_overview", "general_support"}:
            continue
        keywords = profile.get("keywords", [])
        score = 0
        for keyword in keywords:
            if _keyword_matches(normalized, str(keyword)):
                score += max(1, len(str(keyword).split()))
        if score > best_score:
            best_signature = signature
            best_score = score

    return best_signature if best_score > 0 else "general_support"


def get_issue_profile(signature: str) -> dict[str, Any]:
    return dict(ISSUE_PROFILES.get(signature, ISSUE_PROFILES["general_support"]))


def summarize_issue(text: str) -> dict[str, Any]:
    signature = detect_issue_signature(text)
    profile = get_issue_profile(signature)
    return {"signature": signature, **profile}


