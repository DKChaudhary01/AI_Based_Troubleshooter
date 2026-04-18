from __future__ import annotations

import ctypes
import difflib
import json
import os
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any

from assistant_automation import cancel_automation, create_alarm, create_routine, create_timer, list_automations
from custom_tools import (
    custom_tool_prompt_rows,
    delete_custom_tool,
    get_custom_tool,
    list_custom_tools,
    match_custom_tool_from_text,
    resolve_custom_tool,
    save_custom_tool,
)
from self_improvement import (
    delete_self_improvement,
    list_self_improvements,
    resolve_self_improvement,
    save_self_improvement,
    update_self_improvement_status,
)

try:
    import comtypes  # type: ignore
    from comtypes import CLSCTX_ALL  # type: ignore
    from pycaw.pycaw import AudioUtilities  # type: ignore
except Exception:
    comtypes = None
    CLSCTX_ALL = None
    AudioUtilities = None

ACTION_LIBRARY: dict[str, dict[str, Any]] = {
    "system.open_settings_home": {
        "id": "system.open_settings_home",
        "label": "Open Settings",
        "summary": "Open the main Windows Settings app.",
        "kind": "uri",
        "target": "ms-settings:",
        "requires_admin": False,
        "risk": "none",
    },
    "system.open_task_manager": {
        "id": "system.open_task_manager",
        "label": "Open Task Manager",
        "summary": "Open Task Manager to inspect resource-heavy apps.",
        "kind": "cmd",
        "command": ["cmd", "/c", "start", "", "taskmgr"],
        "requires_admin": False,
        "risk": "none",
    },
    "system.open_powershell": {
        "id": "system.open_powershell",
        "label": "Open PowerShell",
        "summary": "Launch a new PowerShell window for guided commands.",
        "kind": "cmd",
        "command": ["cmd", "/c", "start", "", "powershell"],
        "requires_admin": False,
        "risk": "low",
    },
    "network.flush_dns": {
        "id": "network.flush_dns",
        "label": "Flush DNS cache",
        "summary": "Clear cached DNS records that may be stale or corrupt.",
        "kind": "cmd",
        "command": ["ipconfig", "/flushdns"],
        "requires_admin": False,
        "risk": "low",
    },
    "network.reset_winsock": {
        "id": "network.reset_winsock",
        "label": "Reset Winsock",
        "summary": "Reset the Windows network socket catalog.",
        "kind": "cmd",
        "command": ["netsh", "winsock", "reset"],
        "requires_admin": True,
        "risk": "medium",
    },
    "network.open_status": {
        "id": "network.open_status",
        "label": "Open Network Status",
        "summary": "Open the Windows network status settings page.",
        "kind": "uri",
        "target": "ms-settings:network-status",
        "requires_admin": False,
        "risk": "none",
    },
    "network.open_proxy_settings": {
        "id": "network.open_proxy_settings",
        "label": "Open Proxy Settings",
        "summary": "Open proxy settings to inspect manual proxy configuration.",
        "kind": "uri",
        "target": "ms-settings:network-proxy",
        "requires_admin": False,
        "risk": "none",
    },
    "performance.open_startup_apps": {
        "id": "performance.open_startup_apps",
        "label": "Open Startup Apps",
        "summary": "Review apps that launch automatically with Windows.",
        "kind": "uri",
        "target": "ms-settings:startupapps",
        "requires_admin": False,
        "risk": "none",
    },
    "storage.disk_cleanup": {
        "id": "storage.disk_cleanup",
        "label": "Launch Disk Cleanup",
        "summary": "Start the Windows Disk Cleanup utility.",
        "kind": "cmd",
        "command": ["cmd", "/c", "start", "", "cleanmgr"],
        "requires_admin": False,
        "risk": "low",
    },
    "storage.open_storage_settings": {
        "id": "storage.open_storage_settings",
        "label": "Open Storage Settings",
        "summary": "Open Storage settings to review temporary files and large apps.",
        "kind": "uri",
        "target": "ms-settings:storagesense",
        "requires_admin": False,
        "risk": "none",
    },
    "config.open_env_vars": {
        "id": "config.open_env_vars",
        "label": "Open Environment Variables",
        "summary": "Open the environment variable editor for PATH and SDK fixes.",
        "kind": "cmd",
        "command": ["cmd", "/c", "start", "", "rundll32.exe", "sysdm.cpl,EditEnvironmentVariables"],
        "requires_admin": False,
        "risk": "low",
    },
    "config.open_advanced_system_settings": {
        "id": "config.open_advanced_system_settings",
        "label": "Open Advanced System Settings",
        "summary": "Open System Properties for advanced environment and performance options.",
        "kind": "cmd",
        "command": ["cmd", "/c", "start", "", "SystemPropertiesAdvanced.exe"],
        "requires_admin": False,
        "risk": "none",
    },
    "config.open_device_manager": {
        "id": "config.open_device_manager",
        "label": "Open Device Manager",
        "summary": "Review drivers and devices with warnings or failures.",
        "kind": "cmd",
        "command": ["cmd", "/c", "start", "", "devmgmt.msc"],
        "requires_admin": False,
        "risk": "none",
    },
    "config.open_apps_features": {
        "id": "config.open_apps_features",
        "label": "Open Installed Apps",
        "summary": "Open Apps & Features to inspect, repair, or uninstall software.",
        "kind": "uri",
        "target": "ms-settings:appsfeatures",
        "requires_admin": False,
        "risk": "none",
    },
    "config.open_windows_update": {
        "id": "config.open_windows_update",
        "label": "Open Windows Update",
        "summary": "Open Windows Update to install missing patches and drivers.",
        "kind": "uri",
        "target": "ms-settings:windowsupdate",
        "requires_admin": False,
        "risk": "none",
    },
    "privacy.open_camera_settings": {
        "id": "privacy.open_camera_settings",
        "label": "Open Camera Privacy Settings",
        "summary": "Review which apps can access the camera.",
        "kind": "uri",
        "target": "ms-settings:privacy-webcam",
        "requires_admin": False,
        "risk": "none",
    },
    "privacy.open_microphone_settings": {
        "id": "privacy.open_microphone_settings",
        "label": "Open Microphone Privacy Settings",
        "summary": "Review which apps can access the microphone.",
        "kind": "uri",
        "target": "ms-settings:privacy-microphone",
        "requires_admin": False,
        "risk": "none",
    },
    "audio.open_sound_settings": {
        "id": "audio.open_sound_settings",
        "label": "Open Sound Settings",
        "summary": "Open Windows sound settings to review the default input device and mic levels.",
        "kind": "uri",
        "target": "ms-settings:sound",
        "requires_admin": False,
        "risk": "none",
    },
    "privacy.enable_camera_access": {
        "id": "privacy.enable_camera_access",
        "label": "Enable camera access",
        "summary": "Turn on Windows camera privacy access and open the review page.",
        "kind": "powershell",
        "requires_admin": True,
        "risk": "medium",
    },
    "privacy.enable_microphone_access": {
        "id": "privacy.enable_microphone_access",
        "label": "Enable microphone access",
        "summary": "Turn on Windows microphone privacy access and open the review page.",
        "kind": "powershell",
        "requires_admin": True,
        "risk": "medium",
    },
    "driver.scan_devices": {
        "id": "driver.scan_devices",
        "label": "Scan for hardware changes",
        "summary": "Ask Windows to rescan connected devices and refresh missing hardware.",
        "kind": "cmd",
        "command": ["pnputil", "/scan-devices"],
        "requires_admin": False,
        "risk": "low",
    },
    "driver.start_windows_update_scan": {
        "id": "driver.start_windows_update_scan",
        "label": "Check Windows Update for drivers",
        "summary": "Open Windows Update and ask it to scan for device and system updates.",
        "kind": "powershell",
        "requires_admin": False,
        "risk": "low",
    },
    "driver.install_windows_updates": {
        "id": "driver.install_windows_updates",
        "label": "Install available Windows updates",
        "summary": "Ask Windows Update to install already discovered updates, including drivers when available.",
        "kind": "powershell",
        "requires_admin": False,
        "risk": "medium",
    },
    "repair.sfc_scan": {
        "id": "repair.sfc_scan",
        "label": "Run System File Checker",
        "summary": "Start an SFC scan to repair protected Windows system files.",
        "kind": "cmd",
        "command": ["sfc", "/scannow"],
        "requires_admin": True,
        "risk": "medium",
    },
    "repair.dism_scan": {
        "id": "repair.dism_scan",
        "label": "Run DISM ScanHealth",
        "summary": "Inspect the Windows component store for corruption.",
        "kind": "cmd",
        "command": ["DISM", "/Online", "/Cleanup-Image", "/ScanHealth"],
        "requires_admin": True,
        "risk": "medium",
    },
    "install.vcpp_x64": {
        "id": "install.vcpp_x64",
        "label": "Open Visual C++ Runtime Download",
        "summary": "Open Microsoft's official Visual C++ Redistributable download page.",
        "kind": "url",
        "target": "https://aka.ms/vs/17/release/vc_redist.x64.exe",
        "requires_admin": False,
        "risk": "low",
    },
    "audio.set_volume": {
        "id": "audio.set_volume",
        "label": "Set system volume",
        "summary": "Set the Windows master volume to a specific percentage.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["percent"],
    },
    "audio.toggle_mute": {
        "id": "audio.toggle_mute",
        "label": "Toggle mute",
        "summary": "Mute or unmute the Windows master volume.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["muted"],
    },
    "display.set_brightness": {
        "id": "display.set_brightness",
        "label": "Set display brightness",
        "summary": "Set display brightness to a specific percentage when the device supports it.",
        "kind": "powershell",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["percent"],
    },
    "wireless.set_bluetooth": {
        "id": "wireless.set_bluetooth",
        "label": "Set Bluetooth state",
        "summary": "Turn Bluetooth on or off for detected Bluetooth adapters. This may disconnect Bluetooth accessories.",
        "kind": "powershell",
        "requires_admin": True,
        "risk": "medium",
        "parameter_fields": ["enabled"],
    },
    "network.set_wifi": {
        "id": "network.set_wifi",
        "label": "Set Wi-Fi state",
        "summary": "Turn Wi-Fi on or off for detected wireless adapters. Turning it off will disconnect this PC from Wi-Fi.",
        "kind": "powershell",
        "requires_admin": True,
        "risk": "medium",
        "parameter_fields": ["enabled"],
    },
    "app.open_known": {
        "id": "app.open_known",
        "label": "Open app",
        "summary": "Open an approved local app or Windows utility.",
        "kind": "cmd",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": ["app"],
    },
    "media.open_platform_search": {
        "id": "media.open_platform_search",
        "label": "Open media platform search",
        "summary": "Open the requested media in the best available app or playback target.",
        "kind": "local",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": ["platform", "query"],
    },
    "media.open_platform_home": {
        "id": "media.open_platform_home",
        "label": "Open media platform",
        "summary": "Open the requested media platform on this PC or in the default browser.",
        "kind": "local",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": ["platform"],
    },
    "media.transport": {
        "id": "media.transport",
        "label": "Control media playback",
        "summary": "Send a play, pause, next, or previous media key to the active player.",
        "kind": "local",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": ["command"],
    },
    "web.open_website_search": {
        "id": "web.open_website_search",
        "label": "Open website",
        "summary": "Open the official website search for the requested brand or product in the default browser.",
        "kind": "url",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": ["query"],
    },
    "web.open_url": {
        "id": "web.open_url",
        "label": "Open link",
        "summary": "Open a specific support, documentation, or download URL in the default browser.",
        "kind": "url",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": ["url", "label", "summary"],
    },
    "tool.run_christitus_winutil": {
        "id": "tool.run_christitus_winutil",
        "label": "Run Chris Titus WinUtil",
        "summary": "Run the official Chris Titus Tech WinUtil PowerShell launcher. This downloads and executes the latest script from the official site.",
        "kind": "powershell",
        "requires_admin": True,
        "risk": "high",
    },
    "tool.open_christitus_winutil_docs": {
        "id": "tool.open_christitus_winutil_docs",
        "label": "Open WinUtil Documentation",
        "summary": "Open the official WinUtil documentation in the default browser.",
        "kind": "url",
        "target": "https://winutil.christitus.com/",
        "requires_admin": False,
        "risk": "low",
    },
    "runtime.install_package": {
        "id": "runtime.install_package",
        "label": "Install or update runtime",
        "summary": "Install or update a runtime using the preferred Windows package manager.",
        "kind": "powershell",
        "requires_admin": True,
        "risk": "medium",
        "parameter_fields": ["runtime", "version", "keep_existing"],
    },
    "schedule.create_timer": {
        "id": "schedule.create_timer",
        "label": "Start timer",
        "summary": "Create a local timer that alerts you when the countdown finishes.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["seconds", "label"],
    },
    "schedule.create_alarm": {
        "id": "schedule.create_alarm",
        "label": "Set alarm",
        "summary": "Create a local alarm for a specific time.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["time_iso", "label"],
    },
    "schedule.create_routine": {
        "id": "schedule.create_routine",
        "label": "Create routine",
        "summary": "Create a recurring desktop routine that runs a known local action on a schedule.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["label", "schedule_kind", "time_hhmm", "days", "action_id", "action_params"],
    },
    "schedule.list_entries": {
        "id": "schedule.list_entries",
        "label": "Show scheduled automations",
        "summary": "List the current alarms, timers, or routines created through the assistant.",
        "kind": "local",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": ["kind"],
    },
    "schedule.cancel_entry": {
        "id": "schedule.cancel_entry",
        "label": "Cancel scheduled automation",
        "summary": "Cancel a timer, alarm, or routine created through the assistant.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["kind", "query"],
    },
    "builder.save_custom_tool": {
        "id": "builder.save_custom_tool",
        "label": "Save custom tool",
        "summary": "Create or update a custom assistant tool so it becomes available immediately.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["tool_id", "label", "summary", "kind", "aliases", "requires_admin", "risk", "command", "script", "target"],
    },
    "builder.remove_custom_tool": {
        "id": "builder.remove_custom_tool",
        "label": "Remove custom tool",
        "summary": "Remove a custom assistant tool by name, alias, or id.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["query"],
    },
    "builder.list_custom_tools": {
        "id": "builder.list_custom_tools",
        "label": "List custom tools",
        "summary": "Show the custom assistant tools that were added at runtime.",
        "kind": "local",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": [],
    },
    "improvement.save_item": {
        "id": "improvement.save_item",
        "label": "Save self-improvement item",
        "summary": "Create or update a persistent self-improvement task for the assistant.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["item_id", "query", "title", "summary", "priority", "status", "tags", "source", "suggested_changes", "feedback_count", "feedback_increment", "last_feedback_at"],
    },
    "improvement.remove_item": {
        "id": "improvement.remove_item",
        "label": "Remove self-improvement item",
        "summary": "Remove a self-improvement task by name or id.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["query"],
    },
    "improvement.list_items": {
        "id": "improvement.list_items",
        "label": "List self-improvement items",
        "summary": "Show the assistant self-improvement backlog.",
        "kind": "local",
        "requires_admin": False,
        "risk": "none",
        "parameter_fields": ["status"],
    },
    "improvement.update_status": {
        "id": "improvement.update_status",
        "label": "Update self-improvement status",
        "summary": "Change a self-improvement item to planned, active, done, or dismissed.",
        "kind": "local",
        "requires_admin": False,
        "risk": "low",
        "parameter_fields": ["query", "status"],
    },
}

KNOWN_APPS: dict[str, dict[str, Any]] = {
    "settings": {"label": "Settings", "kind": "uri", "target": "ms-settings:"},
    "display settings": {"label": "Display Settings", "kind": "uri", "target": "ms-settings:display"},
    "sound settings": {"label": "Sound Settings", "kind": "uri", "target": "ms-settings:sound"},
    "mouse and touchpad settings": {"label": "Mouse & Touchpad Settings", "kind": "uri", "target": "ms-settings:mousetouchpad"},
    "this pc": {"label": "This PC", "kind": "cmd", "command": ["cmd", "/c", "start", "", "explorer", "shell:MyComputerFolder"]},
    "downloads": {"label": "Downloads Folder", "kind": "cmd", "command": ["cmd", "/c", "start", "", "explorer", "shell:Downloads"]},
    "task manager": {"label": "Task Manager", "kind": "cmd", "command": ["cmd", "/c", "start", "", "taskmgr"]},
    "notepad": {"label": "Notepad", "kind": "cmd", "command": ["cmd", "/c", "start", "", "notepad"]},
    "calculator": {"label": "Calculator", "kind": "cmd", "command": ["cmd", "/c", "start", "", "calc"]},
    "paint": {"label": "Paint", "kind": "cmd", "command": ["cmd", "/c", "start", "", "mspaint"]},
    "photos": {"label": "Photos", "kind": "uri", "target": "ms-photos:"},
    "camera": {"label": "Camera", "kind": "uri", "target": "microsoft.windows.camera:"},
    "clock": {"label": "Clock", "kind": "uri", "target": "ms-clock:"},
    "camera settings": {"label": "Camera Privacy Settings", "kind": "uri", "target": "ms-settings:privacy-webcam"},
    "microphone settings": {"label": "Microphone Privacy Settings", "kind": "uri", "target": "ms-settings:privacy-microphone"},
    "amazon": {"label": "Amazon", "kind": "url", "target": "https://www.amazon.com/"},
    "google drive": {"label": "Google Drive", "kind": "url", "target": "https://drive.google.com/"},
    "xbox": {"label": "Xbox", "kind": "url", "target": "https://www.xbox.com/"},
    "file explorer": {"label": "File Explorer", "kind": "cmd", "command": ["cmd", "/c", "start", "", "explorer"]},
    "explorer": {"label": "File Explorer", "kind": "cmd", "command": ["cmd", "/c", "start", "", "explorer"]},
    "command prompt": {"label": "Command Prompt", "kind": "cmd", "command": ["cmd", "/c", "start", "", "cmd"]},
    "cmd": {"label": "Command Prompt", "kind": "cmd", "command": ["cmd", "/c", "start", "", "cmd"]},
    "powershell": {"label": "PowerShell", "kind": "cmd", "command": ["cmd", "/c", "start", "", "powershell"]},
    "environment variables": {"label": "Environment Variables", "kind": "cmd", "command": ["cmd", "/c", "start", "", "rundll32.exe", "sysdm.cpl,EditEnvironmentVariables"]},
    "device manager": {"label": "Device Manager", "kind": "cmd", "command": ["cmd", "/c", "start", "", "devmgmt.msc"]},
    "control panel": {"label": "Control Panel", "kind": "cmd", "command": ["cmd", "/c", "start", "", "control"]},
}

APP_ALIASES = {
    "calc": "calculator",
    "calculator": "calculator",
    "camera": "camera",
    "camera app": "camera",
    "clock": "clock",
    "alarm": "clock",
    "alarms": "clock",
    "timer": "clock",
    "timers": "clock",
    "camera settings": "camera settings",
    "camera privacy settings": "camera settings",
    "webcam settings": "camera settings",
    "display": "display settings",
    "display setting": "display settings",
    "display settings": "display settings",
    "screen settings": "display settings",
    "screen setting": "display settings",
    "monitor settings": "display settings",
    "sound": "sound settings",
    "sound setting": "sound settings",
    "sound settings": "sound settings",
    "audio": "sound settings",
    "audio settings": "sound settings",
    "speaker settings": "sound settings",
    "mouse": "mouse and touchpad settings",
    "mouse settings": "mouse and touchpad settings",
    "touchpad": "mouse and touchpad settings",
    "touchpad settings": "mouse and touchpad settings",
    "mouse and touchpad": "mouse and touchpad settings",
    "mouse and touchpad settings": "mouse and touchpad settings",
    "paint": "paint",
    "mspaint": "paint",
    "photo": "photos",
    "photos": "photos",
    "this pc": "this pc",
    "my pc": "this pc",
    "my computer": "this pc",
    "computer": "this pc",
    "pc": "this pc",
    "downloads": "downloads",
    "download": "downloads",
    "download folder": "downloads",
    "downloads folder": "downloads",
    "downloads directory": "downloads",
    "downlaod folder": "downloads",
    "downlaod foler": "downloads",
    "downlaods folder": "downloads",
    "amazon": "amazon",
    "amazon website": "amazon",
    "amazon site": "amazon",
    "drive": "google drive",
    "google drive": "google drive",
    "google drive website": "google drive",
    "gdrive": "google drive",
    "xbox": "xbox",
    "xbox app": "xbox",
    "xbox website": "xbox",
    "file explorer": "file explorer",
    "explorer": "explorer",
    "settings": "settings",
    "windows settings": "settings",
    "microphone settings": "microphone settings",
    "microphone privacy settings": "microphone settings",
    "mic settings": "microphone settings",
    "notepad": "notepad",
    "task manager": "task manager",
    "command prompt": "command prompt",
    "cmd": "cmd",
    "powershell": "powershell",
    "environment variable": "environment variables",
    "environment variables": "environment variables",
    "environment variable settings": "environment variables",
    "environment variables settings": "environment variables",
    "environment variable editor": "environment variables",
    "environment variables editor": "environment variables",
    "env variable": "environment variables",
    "env variables": "environment variables",
    "env var": "environment variables",
    "env vars": "environment variables",
    "device manager": "device manager",
    "control panel": "control panel",
}

MEDIA_PLATFORM_ALIASES = {
    "youtube": "youtube",
    "yt": "youtube",
    "spotify": "spotify",
    "apple music": "apple_music",
    "music": "apple_music",
    "netflix": "netflix",
    "prime video": "prime_video",
    "amazon prime video": "prime_video",
    "prime": "prime_video",
    "amazon music": "amazon_music",
    "disney plus": "disney_plus",
    "disney+": "disney_plus",
    "hotstar": "hotstar",
    "jio cinema": "jio_cinema",
    "jiocinema": "jio_cinema",
}

MEDIA_PLATFORM_LABELS = {
    "youtube": "YouTube",
    "spotify": "Spotify",
    "apple_music": "Apple Music",
    "netflix": "Netflix",
    "prime_video": "Prime Video",
    "amazon_music": "Amazon Music",
    "disney_plus": "Disney+",
    "hotstar": "Hotstar",
    "jio_cinema": "JioCinema",
}

MEDIA_TRANSPORT_ALIASES = {
    "pause": "pause",
    "pause media": "pause",
    "pause music": "pause",
    "pause song": "pause",
    "pause video": "pause",
    "pause playback": "pause",
    "play": "play",
    "play media": "play",
    "play music": "play",
    "play song": "play",
    "resume": "play",
    "resume media": "play",
    "resume music": "play",
    "resume playback": "play",
    "continue": "play",
    "continue media": "play",
    "continue music": "play",
    "continue playback": "play",
    "next": "next",
    "next song": "next",
    "next track": "next",
    "next media": "next",
    "skip": "next",
    "skip song": "next",
    "skip track": "next",
    "previous": "previous",
    "previous song": "previous",
    "previous track": "previous",
    "previous media": "previous",
    "prev": "previous",
    "last song": "previous",
    "back song": "previous",
}

MEDIA_TRANSPORT_LABELS = {
    "pause": "Pause media",
    "play": "Play media",
    "next": "Next track",
    "previous": "Previous track",
}

MEDIA_TRANSPORT_KEYS = {
    "pause": 0xB3,
    "play": 0xB3,
    "next": 0xB0,
    "previous": 0xB1,
}

INSTALL_TOOL_ALIASES = {
    "christitus": "christitus_winutil",
    "chris titus": "christitus_winutil",
    "chirstitus": "christitus_winutil",
    "chris titus tool": "christitus_winutil",
    "chirstitus tool": "christitus_winutil",
    "christitus powershell tool": "christitus_winutil",
    "chirstitus powershell tool": "christitus_winutil",
    "winutil": "christitus_winutil",
    "win util": "christitus_winutil",
    "windows utility": "christitus_winutil",
    "chris titus winutil": "christitus_winutil",
    "christitus winutil": "christitus_winutil",
    "chirstitus winutil": "christitus_winutil",
    "chris titus windows utility": "christitus_winutil",
}

INSTALL_TOOL_DETAILS: dict[str, dict[str, str]] = {
    "christitus_winutil": {
        "label": "Chris Titus WinUtil",
        "command": 'irm "https://christitus.com/win" | iex',
        "docs_url": "https://winutil.christitus.com/",
        "site_url": "https://christitus.com/winutil-in-2026/",
    },
}

RUNTIME_INSTALLERS: dict[str, dict[str, str]] = {
    "nodejs": {
        "label": "Node.js LTS",
        "winget_id": "OpenJS.NodeJS.LTS",
        "choco_id": "nodejs-lts",
        "side_by_side": "false",
        "note": "Node.js package-manager installs usually replace the previous global version instead of keeping both.",
    },
    "python": {
        "label": "Python",
        "winget_id": "Python.Python.3.13",
        "choco_id": "python",
        "side_by_side": "true",
        "note": "Python can often coexist across versions, and this app can use the official installer options to add the new runtime to PATH, keep the launcher, and preserve older installs when you choose that path.",
        "default_family": "3.13",
    },
    "rust": {
        "label": "Rust",
        "winget_id": "Rustlang.Rustup",
        "choco_id": "rustup.install",
        "side_by_side": "false",
        "note": "Rustup manages toolchains inside one installation, so package-manager updates normally reuse the same base install.",
    },
    "java": {
        "label": "Java JDK",
        "winget_id": "EclipseAdoptium.Temurin.21.JDK",
        "choco_id": "temurin21",
        "side_by_side": "true",
        "note": "Temurin JDK installs can usually coexist across versions when the installer supports side-by-side layouts.",
    },
    "go": {
        "label": "Go",
        "winget_id": "GoLang.Go",
        "choco_id": "golang",
        "side_by_side": "false",
        "note": "Go package-manager installs usually update the shared Go location in place.",
    },
    "docker": {
        "label": "Docker Desktop",
        "winget_id": "Docker.DockerDesktop",
        "choco_id": "docker-desktop",
        "side_by_side": "false",
        "note": "Docker Desktop updates replace the main desktop application rather than keeping multiple installs.",
    },
    "git": {
        "label": "Git",
        "winget_id": "Git.Git",
        "choco_id": "git",
        "side_by_side": "false",
        "note": "Git for Windows installs normally replace the previous version instead of keeping both.",
    },
    "ruby": {
        "label": "Ruby",
        "winget_id": "RubyInstallerTeam.RubyWithDevKit.3.4",
        "choco_id": "ruby",
        "side_by_side": "true",
        "note": "RubyInstaller often allows multiple versions to coexist when installed to separate folders.",
    },
}

RUNTIME_INSTALL_OPTION_FIELDS: dict[str, list[dict[str, Any]]] = {
    "nodejs": [
        {"key": "install_all_users", "label": "Install for all users (machine-wide)", "default": True},
        {"key": "add_to_path", "label": "Add Node.js to PATH first", "default": True},
    ],
    "python": [
        {"key": "keep_existing", "label": "Keep previous version installed too", "default": True},
        {"key": "add_to_path", "label": "Add the new Python install to PATH first", "default": True},
        {"key": "install_all_users", "label": "Install for all users (machine-wide)", "default": True},
        {"key": "associate_files", "label": "Enable Python file associations (.py, .pyw)", "default": True},
        {"key": "shortcuts", "label": "Create Python shortcuts", "default": True},
        {"key": "include_launcher", "label": "Keep the Python launcher installed", "default": True},
        {"key": "launcher_all_users", "label": "Make launcher available for all users", "default": True},
        {"key": "include_debug", "label": "Download debugging binaries", "default": False},
        {"key": "include_symbols", "label": "Download debugging symbols", "default": False},
        {"key": "compile_all", "label": "Precompile the standard library", "default": False},
    ],
    "rust": [
        {"key": "add_to_path", "label": "Keep Cargo and Rust on PATH", "default": True},
    ],
    "java": [
        {"key": "keep_existing", "label": "Keep previous version installed too", "default": True},
        {"key": "install_all_users", "label": "Install for all users (machine-wide)", "default": True},
        {"key": "add_to_path", "label": "Add Java to PATH first", "default": True},
        {"key": "set_java_home", "label": "Set JAVA_HOME to the selected JDK", "default": True},
    ],
    "go": [
        {"key": "install_all_users", "label": "Install for all users (machine-wide)", "default": True},
        {"key": "add_to_path", "label": "Add Go to PATH first", "default": True},
        {"key": "set_go_root", "label": "Set GOROOT to the installed Go location", "default": True},
    ],
    "docker": [
        {"key": "add_to_path", "label": "Add Docker CLI tools to PATH", "default": True},
    ],
    "git": [
        {"key": "install_all_users", "label": "Install for all users (machine-wide)", "default": True},
        {"key": "add_to_path", "label": "Add Git command-line tools to PATH", "default": True},
    ],
    "ruby": [
        {"key": "keep_existing", "label": "Keep previous version installed too", "default": True},
        {"key": "install_all_users", "label": "Install for all users (machine-wide)", "default": True},
        {"key": "add_to_path", "label": "Add Ruby to PATH first", "default": True},
    ],
}


def _runtime_supports_side_by_side(runtime_key: str) -> bool:
    return str((RUNTIME_INSTALLERS.get(runtime_key) or {}).get("side_by_side") or "").strip().lower() == "true"


def _parse_toggle(value: Any, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in {"1", "true", "yes", "y", "on", "enable", "enabled"}:
        return True
    if text in {"0", "false", "no", "n", "off", "disable", "disabled"}:
        return False
    return default


def _snake_to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


def _runtime_option_fields(runtime_key: str) -> list[dict[str, Any]]:
    return [dict(field) for field in RUNTIME_INSTALL_OPTION_FIELDS.get(runtime_key, [])]


def _runtime_option_defaults(runtime_key: str) -> dict[str, bool]:
    return {str(field["key"]): bool(field.get("default", False)) for field in _runtime_option_fields(runtime_key)}


def _get_param_value(params: dict[str, Any], key: str, default: Any = None) -> Any:
    if key in params:
        return params[key]
    camel = _snake_to_camel(key)
    if camel in params:
        return params[camel]
    return default


def _parse_keep_existing(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    return text in {"1", "true", "yes", "y", "keep", "keep_existing", "keep-existing", "side_by_side", "side-by-side", "both"}


def _parse_positive_int(value: Any) -> int | None:
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _parse_string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except Exception:
                parsed = None
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        return [part.strip() for part in re.split(r"[,\n|]+", text) if part.strip()]
    return []


def _parse_command_parts(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(part).strip() for part in value if str(part).strip()]
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except Exception:
                parsed = None
            if isinstance(parsed, list):
                return [str(part).strip() for part in parsed if str(part).strip()]
        return [part for part in re.split(r"\s+", text) if part]
    return []


def _extract_version_token(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    match = re.search(r"(\d+(?:\.\d+){1,3}[A-Za-z0-9.+_-]*)", text)
    return match.group(1) if match else text


def _family_sort_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", value))


def _python_family_from_version(version: str, fallback: str = "3.13") -> str:
    normalized = _extract_version_token(version)
    match = re.match(r"^(\d+\.\d+)", normalized)
    if match:
        return match.group(1)
    return fallback


def _list_winget_versions(package_id: str, limit: int = 12) -> list[str]:
    command = [
        "winget",
        "show",
        "--id",
        package_id,
        "--versions",
        "--accept-source-agreements",
        "--disable-interactivity",
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
    output = f"{completed.stdout or ''}\n{completed.stderr or ''}"
    versions: list[str] = []
    seen: set[str] = set()

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.lower() in {"version", "versions", "--------", "-------", "---------"}:
            continue
        if re.search(r"(found |attempting to update the source|failed in attempting|downloading|█|▒|\\|/|\|)", line, re.IGNORECASE):
            continue
        if not re.match(r"^[0-9][0-9A-Za-z.+_-]*$", line):
            continue
        if line.lower() in seen:
            continue
        seen.add(line.lower())
        versions.append(line)
        if len(versions) >= limit:
            break

    return versions


def _list_python_families(limit: int = 8) -> list[dict[str, str]]:
    if not shutil.which("winget"):
        return []

    completed = subprocess.run(
        ["winget", "search", "Python.Python"],
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    output = f"{completed.stdout or ''}\n{completed.stderr or ''}"
    families: list[str] = []
    seen: set[str] = set()

    for raw_line in output.splitlines():
        line = raw_line.strip()
        match = re.search(r"\bPython\.Python\.(3\.\d+)\b", line)
        if not match:
            continue
        family = match.group(1)
        if family in seen:
            continue
        seen.add(family)
        families.append(family)

    families.sort(key=_family_sort_key, reverse=True)
    return [{"value": family, "label": f"Python {family}"} for family in families[:limit]]


def _mark_current_versions(versions: list[str], current_version: str) -> list[dict[str, Any]]:
    normalized_current = _extract_version_token(current_version)
    items: list[dict[str, Any]] = []
    for version in versions:
        is_current = bool(normalized_current and version == normalized_current)
        items.append({
            "value": version,
            "label": f"{version} (current)" if is_current else version,
            "is_current": is_current,
        })
    return items


def _python_install_option_defaults() -> dict[str, bool]:
    return _runtime_option_defaults("python")


def _normalize_schedule_kind(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in {"weekly", "week", "weekday"}:
        return "weekly"
    return "daily"


def _normalize_schedule_days(value: Any) -> list[str]:
    if isinstance(value, str):
        raw_items = re.split(r"[\s,|/]+", value)
    elif isinstance(value, (list, tuple, set)):
        raw_items = [str(item) for item in value]
    else:
        raw_items = []

    day_map = {
        "mon": "MON",
        "monday": "MON",
        "tue": "TUE",
        "tues": "TUE",
        "tuesday": "TUE",
        "wed": "WED",
        "wednesday": "WED",
        "thu": "THU",
        "thur": "THU",
        "thurs": "THU",
        "thursday": "THU",
        "fri": "FRI",
        "friday": "FRI",
        "sat": "SAT",
        "saturday": "SAT",
        "sun": "SUN",
        "sunday": "SUN",
        "weekday": "MON",
    }
    days: list[str] = []
    for raw in raw_items:
        mapped = day_map.get(str(raw or "").strip().lower())
        if mapped and mapped not in days:
            days.append(mapped)
    return days


def _normalize_hhmm(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("A routine time is required.")
    if re.match(r"^\d{2}:\d{2}$", text):
        return text
    try:
        parsed = datetime.strptime(text, "%I:%M %p")
    except ValueError:
        try:
            parsed = datetime.strptime(text, "%I %p")
        except ValueError as exc:
            raise ValueError("Routine time must be a valid local time like 09:00 or 9 PM.") from exc
    return parsed.strftime("%H:%M")


def list_runtime_versions(
    runtime_key: str,
    limit: int = 12,
    *,
    current_version: str = "",
    family: str = "",
) -> dict[str, Any]:
    details = RUNTIME_INSTALLERS.get(runtime_key)
    if not details:
        raise ValueError("Unsupported runtime target.")

    normalized_current = _extract_version_token(current_version)

    if not shutil.which("winget"):
        return {
            "runtime": runtime_key,
            "label": details["label"],
            "versions": [],
            "version_items": [],
            "current_version": normalized_current,
            "side_by_side_supported": _runtime_supports_side_by_side(runtime_key),
            "note": "winget is not available, so version discovery could not run here.",
            "source": "none",
            "install_options": {
                "supported": bool(_runtime_option_fields(runtime_key)),
                "fields": _runtime_option_fields(runtime_key),
                "defaults": _runtime_option_defaults(runtime_key),
            },
        }

    if runtime_key == "python":
        families = _list_python_families()
        fallback_family = str(details.get("default_family") or "3.13")
        selected_family = family.strip() or _python_family_from_version(normalized_current, fallback_family)
        if not re.match(r"^\d+\.\d+$", selected_family):
            selected_family = fallback_family
        if selected_family and all(item["value"] != selected_family for item in families):
            families = [{"value": selected_family, "label": f"Python {selected_family}"}] + families
        package_id = f"Python.Python.{selected_family}"
        versions = _list_winget_versions(package_id, limit)
        if normalized_current and normalized_current not in versions and _python_family_from_version(normalized_current, "") == selected_family:
            versions = [normalized_current, *versions][:limit]
        return {
            "runtime": runtime_key,
            "label": details["label"],
            "current_version": normalized_current,
            "selected_family": selected_family,
            "families": families,
            "versions": versions,
            "version_items": _mark_current_versions(versions, normalized_current),
            "side_by_side_supported": _runtime_supports_side_by_side(runtime_key),
            "note": (
                f"{details.get('note', '')} File associations are the closest official installer option to the shell/context behavior you asked for, "
                "and Add to PATH uses the official PrependPath installer option so the newer install takes PATH priority."
            ).strip(),
            "source": "winget",
            "winget_id": package_id,
            "install_options": {
                "supported": True,
                "fields": _runtime_option_fields(runtime_key),
                "defaults": _python_install_option_defaults(),
            },
        }

    versions = _list_winget_versions(details["winget_id"], limit)
    if normalized_current and normalized_current not in versions:
        versions = [normalized_current, *versions][:limit]

    return {
        "runtime": runtime_key,
        "label": details["label"],
        "current_version": normalized_current,
        "versions": versions,
        "version_items": _mark_current_versions(versions, normalized_current),
        "side_by_side_supported": _runtime_supports_side_by_side(runtime_key),
        "note": details.get("note", ""),
        "source": "winget",
        "install_options": {
            "supported": bool(_runtime_option_fields(runtime_key)),
            "fields": _runtime_option_fields(runtime_key),
            "defaults": _runtime_option_defaults(runtime_key),
        },
    }


def _get_audio_endpoint() -> Any:
    if AudioUtilities is None or CLSCTX_ALL is None or comtypes is None:
        raise RuntimeError("Audio control dependency is missing. Install pycaw and comtypes in the backend environment.")
    comtypes.CoInitialize()
    device = AudioUtilities.GetSpeakers()
    return device.EndpointVolume


def _set_master_volume(percent: int) -> dict[str, Any]:
    volume = _get_audio_endpoint()
    scalar = max(0.0, min(1.0, percent / 100.0))
    volume.SetMasterVolumeLevelScalar(float(scalar), None)
    current = round(float(volume.GetMasterVolumeLevelScalar()) * 100)
    muted = bool(volume.GetMute())
    suffix = ' Speakers are still muted.' if muted else ''
    return {
        "executed": True,
        "status": "completed",
        "output": f"System volume set to {current}%.{suffix}",
        "exit_code": 0,
        "admin_requested": False,
    }


def _set_master_mute(muted: bool) -> dict[str, Any]:
    volume = _get_audio_endpoint()
    volume.SetMute(1 if muted else 0, None)
    current = bool(volume.GetMute())
    state = "muted" if current else "unmuted"
    return {
        "executed": True,
        "status": "completed",
        "output": f"System volume {state}.",
        "exit_code": 0,
        "admin_requested": False,
    }


def _brightness_script(percent: int) -> str:
    return f'''$level = [byte]{percent}
$methods = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction SilentlyContinue
if (-not $methods) {{
  Write-Error "Brightness control is not supported on this device."
  exit 1
}}
$methods | ForEach-Object {{
  Invoke-CimMethod -InputObject $_ -MethodName WmiSetBrightness -Arguments @{{ Timeout = 1; Brightness = $level }} | Out-Null
}}
Write-Output "Display brightness set to {percent}%."'''


def _bluetooth_script(enabled: bool) -> str:
    command = 'Enable-PnpDevice' if enabled else 'Disable-PnpDevice'
    state = 'enabled' if enabled else 'disabled'
    return f'''if (-not (Get-Command {command} -ErrorAction SilentlyContinue)) {{
  Write-Error "{command} is not available on this Windows install."
  exit 1
}}
$devices = Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | Where-Object {{
  $_.FriendlyName -and $_.FriendlyName -notmatch 'Enumerator|RFCOMM'
}}
if (-not $devices) {{
  Write-Error "No Bluetooth adapter was detected."
  exit 1
}}
$failures = @()
foreach ($device in $devices) {{
  try {{
    {command} -InstanceId $device.InstanceId -Confirm:$false -ErrorAction Stop | Out-Null
  }} catch {{
    if ($device.FriendlyName) {{
      $failures += $device.FriendlyName
    }} else {{
      $failures += $device.InstanceId
    }}
  }}
}}
Start-Process "ms-settings:bluetooth"
if ($failures.Count -gt 0) {{
  Write-Error "Bluetooth {state} was only partially applied. Review the Bluetooth settings page."
  exit 1
}}
Write-Output "Bluetooth {state} and the Bluetooth settings page was opened."'''


def _wifi_script(enabled: bool) -> str:
    command = 'Enable-NetAdapter' if enabled else 'Disable-NetAdapter'
    state = 'enabled' if enabled else 'disabled'
    status_filter = "$_.Status -eq 'Disabled'" if enabled else "$_.Status -ne 'Disabled'"
    return f'''if (-not (Get-Command {command} -ErrorAction SilentlyContinue)) {{
  Write-Error "{command} is not available on this Windows install."
  exit 1
}}
$adapters = Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object {{
  $_.InterfaceDescription -match 'Wi-?Fi|Wireless|WLAN|802\\.11' -or $_.Name -match 'Wi-?Fi|Wireless|WLAN'
}}
if (-not $adapters) {{
  Write-Error "No Wi-Fi adapter was detected."
  exit 1
}}
$targets = $adapters | Where-Object {{ {status_filter} }}
if (-not $targets) {{
  Start-Process "ms-settings:network-wifi"
  Write-Output "Wi-Fi is already {state}. Opened the Wi-Fi settings page."
  exit 0
}}
foreach ($adapter in $targets) {{
  {command} -Name $adapter.Name -Confirm:$false -ErrorAction Stop | Out-Null
}}
Start-Process "ms-settings:network-wifi"
Write-Output "Wi-Fi {state} and the Wi-Fi settings page was opened."'''


def _privacy_capability_script(capability: str, settings_target: str, label: str) -> str:
    return f'''$paths = @(
  "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\{capability}",
  "HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\{capability}"
)
foreach ($path in $paths) {{
  if (-not (Test-Path $path)) {{
    New-Item -Path $path -Force | Out-Null
  }}
  New-ItemProperty -Path $path -Name Value -Value Allow -PropertyType String -Force | Out-Null
}}
Start-Process "ms-settings:{settings_target}"
Write-Output "{label} access enabled and the privacy review page was opened."'''


def _windows_update_scan_script(install: bool = False) -> str:
    action = 'StartInstall' if install else 'StartScan'
    message = 'install available Windows updates' if install else 'scan Windows Update for new packages'
    return f'''$uso = Join-Path $env:SystemRoot "System32\\UsoClient.exe"
Start-Process "ms-settings:windowsupdate"
if (Test-Path $uso) {{
  Start-Process -FilePath $uso -ArgumentList "{action}" -WindowStyle Hidden
  Write-Output "Opened Windows Update and asked it to {message}."
}} else {{
  Write-Output "Opened Windows Update, but UsoClient.exe was not found. Continue from the Windows Update page."
}}'''


def _generic_runtime_install_script(runtime_key: str, params: dict[str, Any]) -> str:
    details = RUNTIME_INSTALLERS.get(runtime_key)
    if not details:
        raise ValueError("Unsupported runtime installer target.")
    label = details["label"]
    winget_id = details["winget_id"]
    choco_id = details["choco_id"]
    version = str(params.get("version") or "").strip()
    keep_existing = bool(params.get("keep_existing"))
    install_all_users = bool(params.get("install_all_users"))
    add_to_path = bool(params.get("add_to_path"))
    set_java_home = bool(params.get("set_java_home"))
    set_go_root = bool(params.get("set_go_root"))
    side_by_side_supported = _runtime_supports_side_by_side(runtime_key)
    version_arg = f' --version "{version}"' if version else ""
    winget_uninstall_previous = "" if (keep_existing and side_by_side_supported) else " --uninstall-previous"
    keep_note = details.get("note", "")
    scope = "machine" if install_all_users else "user"
    return f'''$ErrorActionPreference = "Stop"
$winget = Get-Command winget -ErrorAction SilentlyContinue
$choco = Get-Command choco -ErrorAction SilentlyContinue
$runtimeKey = "{runtime_key}"
$version = "{version}"
$keepExisting = {"$true" if keep_existing else "$false"}
$installAllUsers = {"$true" if install_all_users else "$false"}
$addToPath = {"$true" if add_to_path else "$false"}
$setJavaHome = {"$true" if set_java_home else "$false"}
$setGoRoot = {"$true" if set_go_root else "$false"}
$sideBySideSupported = {"$true" if side_by_side_supported else "$false"}
$keepNote = "{keep_note.replace('"', '`"')}"
$installSucceeded = $false
function Set-ScopedEnvironmentValue {{
  param([string]$Name, [string]$Value, [bool]$Machine)
  if (-not $Value) {{ return }}
  $target = if ($Machine) {{ [EnvironmentVariableTarget]::Machine }} else {{ [EnvironmentVariableTarget]::User }}
  [Environment]::SetEnvironmentVariable($Name, $Value, $target)
  [Environment]::SetEnvironmentVariable($Name, $Value, [EnvironmentVariableTarget]::Process)
}}
function Prepend-ScopedPathEntry {{
  param([string]$Entry, [bool]$Machine)
  if (-not $Entry -or -not (Test-Path $Entry)) {{ return }}
  $resolvedEntry = [IO.Path]::GetFullPath($Entry)
  $target = if ($Machine) {{ [EnvironmentVariableTarget]::Machine }} else {{ [EnvironmentVariableTarget]::User }}
  $current = [Environment]::GetEnvironmentVariable("Path", $target)
  $parts = @()
  if ($current) {{
    $parts = $current.Split(';') | Where-Object {{
      $_ -and ([IO.Path]::GetFullPath($_) -ne $resolvedEntry)
    }}
  }}
  $next = ($resolvedEntry, $parts) -join ';'
  [Environment]::SetEnvironmentVariable("Path", $next, $target)
  $processPath = [Environment]::GetEnvironmentVariable("Path", [EnvironmentVariableTarget]::Process)
  $processParts = @()
  if ($processPath) {{
    $processParts = $processPath.Split(';') | Where-Object {{
      $_ -and ([IO.Path]::GetFullPath($_) -ne $resolvedEntry)
    }}
  }}
  [Environment]::SetEnvironmentVariable("Path", (($resolvedEntry, $processParts) -join ';'), [EnvironmentVariableTarget]::Process)
}}
function Get-RuntimeBinCandidates {{
  param([string]$RuntimeKey)
  $paths = @()
  switch ($RuntimeKey) {{
    "nodejs" {{
      $paths += "$env:ProgramFiles\\nodejs"
      $paths += "$env:ProgramFiles(x86)\\nodejs"
      $paths += "$env:LocalAppData\\Programs\\nodejs"
    }}
    "rust" {{
      $paths += "$env:USERPROFILE\\.cargo\\bin"
    }}
    "java" {{
      if (Test-Path "$env:ProgramFiles\\Eclipse Adoptium") {{
        $paths += Get-ChildItem "$env:ProgramFiles\\Eclipse Adoptium" -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending | ForEach-Object {{ Join-Path $_.FullName "bin" }}
      }}
      if (Test-Path "$env:ProgramFiles\\Java") {{
        $paths += Get-ChildItem "$env:ProgramFiles\\Java" -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending | ForEach-Object {{ Join-Path $_.FullName "bin" }}
      }}
    }}
    "go" {{
      $paths += "$env:ProgramFiles\\Go\\bin"
      $paths += (Join-Path $env:USERPROFILE "go\\bin")
    }}
    "docker" {{
      $paths += "$env:ProgramFiles\\Docker\\Docker\\resources\\bin"
    }}
    "git" {{
      $paths += "$env:ProgramFiles\\Git\\cmd"
      $paths += "$env:ProgramFiles\\Git\\bin"
      $paths += "$env:ProgramFiles(x86)\\Git\\cmd"
    }}
    "ruby" {{
      $paths += Get-ChildItem "$env:ProgramFiles" -Directory -Filter "Ruby*" -ErrorAction SilentlyContinue | Sort-Object Name -Descending | ForEach-Object {{ Join-Path $_.FullName "bin" }}
      $paths += Get-ChildItem "$env:LocalAppData\\Programs" -Directory -Filter "Ruby*" -ErrorAction SilentlyContinue | Sort-Object Name -Descending | ForEach-Object {{ Join-Path $_.FullName "bin" }}
    }}
  }}
  $commandName = switch ($RuntimeKey) {{
    "nodejs" {{ "node" }}
    "rust" {{ "rustc" }}
    "java" {{ "java" }}
    "go" {{ "go" }}
    "docker" {{ "docker" }}
    "git" {{ "git" }}
    "ruby" {{ "ruby" }}
    default {{ $null }}
  }}
  if ($commandName) {{
    $command = Get-Command $commandName -ErrorAction SilentlyContinue
    if ($command -and $command.Source) {{
      $paths = @((Split-Path $command.Source -Parent)) + $paths
    }}
  }}
  return $paths | Where-Object {{ $_ -and (Test-Path $_) }} | Select-Object -Unique
}}
function Get-RuntimeHomePath {{
  param([string]$RuntimeKey)
  switch ($RuntimeKey) {{
    "java" {{
      $command = Get-Command java -ErrorAction SilentlyContinue
      if ($command -and $command.Source) {{
        return Split-Path (Split-Path $command.Source -Parent) -Parent
      }}
      $candidate = Get-RuntimeBinCandidates "java" | Select-Object -First 1
      if ($candidate) {{
        return Split-Path $candidate -Parent
      }}
    }}
    "go" {{
      if (Test-Path "$env:ProgramFiles\\Go") {{
        return "$env:ProgramFiles\\Go"
      }}
      $command = Get-Command go -ErrorAction SilentlyContinue
      if ($command -and $command.Source) {{
        return Split-Path (Split-Path $command.Source -Parent) -Parent
      }}
    }}
  }}
  return $null
}}
if ($keepExisting -and -not $sideBySideSupported -and $keepNote) {{
  Write-Output $keepNote
}}
if ($winget) {{
  & $winget.Source install --id "{winget_id}" --exact --scope "{scope}" --accept-source-agreements --accept-package-agreements --disable-interactivity{version_arg}{winget_uninstall_previous}
  if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq 3010) {{
    $installSucceeded = $true
  }}
}}
if (-not $installSucceeded -and $choco) {{
  & $choco.Source install {choco_id}{" --version " + version if version else ""} -y
  if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq 3010) {{
    $installSucceeded = $true
  }}
}}
if (-not $installSucceeded) {{
  Write-Error "Neither winget nor Chocolatey could start the {label} installer."
  exit 1
}}
$postActions = @()
if ($addToPath) {{
  foreach ($pathEntry in (Get-RuntimeBinCandidates $runtimeKey)) {{
    Prepend-ScopedPathEntry $pathEntry $installAllUsers
    $postActions += "PATH<-" + $pathEntry
  }}
}}
if ($setJavaHome) {{
  $javaHome = Get-RuntimeHomePath "java"
  if ($javaHome) {{
    Set-ScopedEnvironmentValue "JAVA_HOME" $javaHome $installAllUsers
    $postActions += "JAVA_HOME=" + $javaHome
  }}
}}
if ($setGoRoot) {{
  $goRoot = Get-RuntimeHomePath "go"
  if ($goRoot) {{
    Set-ScopedEnvironmentValue "GOROOT" $goRoot $installAllUsers
    $postActions += "GOROOT=" + $goRoot
  }}
}}
if ($postActions.Count -gt 0) {{
  Write-Output "Started {label} installation and applied: $($postActions -join ', ')"
}} else {{
  Write-Output "Started {label} installation."
}}
exit 0'''


def _python_install_script(params: dict[str, Any]) -> str:
    version = _extract_version_token(params.get("version", ""))
    family = str(params.get("family") or _python_family_from_version(version, "3.13")).strip()
    if not re.match(r"^\d+\.\d+$", family):
        family = "3.13"
    package_id = f"Python.Python.{family}"
    keep_existing = bool(params.get("keep_existing"))
    install_all_users = bool(params.get("install_all_users"))
    add_to_path = bool(params.get("add_to_path"))
    associate_files = bool(params.get("associate_files"))
    shortcuts = bool(params.get("shortcuts"))
    include_debug = bool(params.get("include_debug"))
    include_symbols = bool(params.get("include_symbols"))
    include_launcher = bool(params.get("include_launcher"))
    launcher_all_users = bool(params.get("launcher_all_users"))
    compile_all = bool(params.get("compile_all"))
    version_arg = f' --version "{version}"' if version else ""
    scope = "machine" if install_all_users else "user"
    label = f"Python {version or family}"
    return f'''$ErrorActionPreference = "Stop"
$winget = Get-Command winget -ErrorAction SilentlyContinue
$choco = Get-Command choco -ErrorAction SilentlyContinue
$version = "{version}"
$family = "{family}"
$keepExisting = {"$true" if keep_existing else "$false"}
$installAllUsers = {"$true" if install_all_users else "$false"}
$addToPath = {"$true" if add_to_path else "$false"}
$associateFiles = {"$true" if associate_files else "$false"}
$shortcuts = {"$true" if shortcuts else "$false"}
$includeDebug = {"$true" if include_debug else "$false"}
$includeSymbols = {"$true" if include_symbols else "$false"}
$includeLauncher = {"$true" if include_launcher else "$false"}
$launcherAllUsers = {"$true" if launcher_all_users else "$false"}
$compileAll = {"$true" if compile_all else "$false"}
$packageId = "{package_id}"
$baseRoot = if ($installAllUsers) {{ Join-Path $env:ProgramFiles "Python" }} else {{ Join-Path $env:LocalAppData "Programs\\Python" }}
$targetDir = $null
if ($keepExisting) {{
  $versionTag = if ($version) {{ $version }} else {{ $family }}
  $sanitizedVersion = ($versionTag -replace '[^0-9A-Za-z]+', '_')
  $sanitizedFamily = ($family -replace '[^0-9A-Za-z]+', '')
  $targetDir = Join-Path $baseRoot ("Python" + $sanitizedFamily + "_" + $sanitizedVersion)
}}
$customArgs = @(
  "InstallAllUsers=" + $(if ($installAllUsers) {{ "1" }} else {{ "0" }}),
  "PrependPath=" + $(if ($addToPath) {{ "1" }} else {{ "0" }}),
  "AppendPath=0",
  "AssociateFiles=" + $(if ($associateFiles -and $includeLauncher) {{ "1" }} else {{ "0" }}),
  "Shortcuts=" + $(if ($shortcuts) {{ "1" }} else {{ "0" }}),
  "Include_debug=" + $(if ($includeDebug) {{ "1" }} else {{ "0" }}),
  "Include_symbols=" + $(if ($includeSymbols) {{ "1" }} else {{ "0" }}),
  "Include_launcher=" + $(if ($includeLauncher) {{ "1" }} else {{ "0" }}),
  "InstallLauncherAllUsers=" + $(if ($includeLauncher -and $launcherAllUsers) {{ "1" }} else {{ "0" }}),
  "CompileAll=" + $(if ($compileAll) {{ "1" }} else {{ "0" }}),
  "Include_pip=1",
  "Include_test=0",
  "Include_tools=1",
  "Include_tcltk=1",
  "Include_doc=1",
  "Include_dev=1"
)
if ($targetDir) {{
  $customArgs += ('TargetDir="' + $targetDir + '"')
}}
$customArgsString = $customArgs -join ' '
if ($winget) {{
  $wingetArgs = @(
    "install",
    "--id", $packageId,
    "--exact",
    "--scope", "{scope}",
    "--accept-source-agreements",
    "--accept-package-agreements",
    "--disable-interactivity",
    "--force"
  )
  if ($version) {{
    $wingetArgs += @("--version", $version)
  }}
  if (-not $keepExisting) {{
    $wingetArgs += "--uninstall-previous"
  }}
  if ($customArgsString) {{
    $wingetArgs += @("--custom", $customArgsString)
  }}
  & $winget.Source @wingetArgs
  if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq 3010) {{
    if ($targetDir) {{
      Write-Output "Started {label} install with official Python options. TargetDir: $targetDir"
    }} else {{
      Write-Output "Started {label} install with official Python options."
    }}
    exit 0
  }}
}}
if ($choco) {{
  & $choco.Source install python{" --version " + version if version else ""} -y
  if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq 3010) {{
    Write-Output "Started {label} installation with Chocolatey fallback. Python-specific install options like PATH priority and extra features are best-effort in this fallback path."
    exit 0
  }}
}}
Write-Error "Neither winget nor Chocolatey could start the Python installer."
exit 1'''


def _runtime_install_script(runtime_key: str, params: dict[str, Any]) -> str:
    if runtime_key == "python":
        return _python_install_script(params)
    return _generic_runtime_install_script(runtime_key, params)


def _parse_percent(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        percent = int(round(float(value)))
    else:
        text = str(value or '').strip()
        match = re.search(r'(\d{1,3})', text)
        if not match:
            return None
        percent = int(match.group(1))
    if percent < 0 or percent > 100:
        return None
    return percent


def _parse_enabled_state(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value or '').strip().lower()
    if text in {'on', 'enable', 'enabled', 'true', '1'}:
        return True
    if text in {'off', 'disable', 'disabled', 'false', '0'}:
        return False
    return None


def _normalize_lookup_text(value: Any) -> str:
    text = str(value or '').strip().lower()
    if not text:
        return ''
    text = re.sub(r"[^a-z0-9+]+", " ", text)
    text = re.sub(r"\b(?:please|the|my|for|me|now|current)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _fuzzy_alias_lookup(value: Any, aliases: dict[str, str], cutoff: float = 0.78) -> str | None:
    normalized = _normalize_lookup_text(value)
    if not normalized:
        return None

    lookup: dict[str, str] = {}
    for alias, resolved in aliases.items():
        key = _normalize_lookup_text(alias)
        if key:
            lookup[key] = resolved

    exact = lookup.get(normalized)
    if exact:
        return exact

    match = difflib.get_close_matches(normalized, list(lookup.keys()), n=1, cutoff=cutoff)
    if match:
        return lookup[match[0]]
    return None


def normalize_known_app_name(value: Any) -> str | None:
    return _fuzzy_alias_lookup(value, APP_ALIASES)


def normalize_custom_tool_name(value: Any) -> str | None:
    tool = resolve_custom_tool(str(value or ""))
    if not tool:
        return None
    return str(tool.get("id") or "").strip() or None


def resolve_custom_tool_request(text: str) -> dict[str, Any] | None:
    return match_custom_tool_from_text(text)


def normalize_known_app_from_text(text: str) -> str | None:
    normalized = str(text or '').lower()
    for alias in sorted(APP_ALIASES, key=len, reverse=True):
        if re.search(rf'\b{re.escape(alias)}\b', normalized):
            return APP_ALIASES[alias]
    return None


def normalize_media_platform(value: Any) -> str | None:
    text = str(value or '').strip().lower()
    if not text:
        return None
    if text in MEDIA_PLATFORM_LABELS:
        return text
    return _fuzzy_alias_lookup(text, MEDIA_PLATFORM_ALIASES)


def normalize_media_transport(value: Any) -> str | None:
    return _fuzzy_alias_lookup(value, MEDIA_TRANSPORT_ALIASES)


def normalize_install_tool_name(value: Any) -> str | None:
    return _fuzzy_alias_lookup(value, INSTALL_TOOL_ALIASES, cutoff=0.72)


def get_install_tool_details(name: str) -> dict[str, str] | None:
    details = INSTALL_TOOL_DETAILS.get(str(name or "").strip().lower())
    return dict(details) if details else None


def _media_platform_label(platform: str) -> str:
    return MEDIA_PLATFORM_LABELS.get(platform, platform.replace('_', ' ').title())


def _media_transport_label(command: str) -> str:
    return MEDIA_TRANSPORT_LABELS.get(command, command.replace('_', ' ').title())


def _fetch_json(url: str, headers: dict[str, str] | None = None) -> Any:
    request = urllib.request.Request(url, headers=headers or {'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def _fetch_text(url: str, headers: dict[str, str] | None = None) -> str:
    request = urllib.request.Request(url, headers=headers or {'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode('utf-8', 'ignore')


def _resolve_youtube_watch_url(query: str) -> str:
    encoded = urllib.parse.quote_plus(query)
    url = f'https://www.youtube.com/results?search_query={encoded}&pbj=1'
    payload = _fetch_text(
        url,
        headers={
            'User-Agent': 'Mozilla/5.0',
            'X-YouTube-Client-Name': '1',
            'X-YouTube-Client-Version': '2.20260403.01.00',
        },
    )
    match = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', payload)
    if not match:
        return f'https://www.youtube.com/results?search_query={encoded}'
    return f'https://www.youtube.com/watch?v={match.group(1)}&autoplay=1'


def _resolve_apple_music_target(query: str) -> str:
    url = 'https://itunes.apple.com/search?' + urllib.parse.urlencode(
        {'term': query, 'media': 'music', 'entity': 'song', 'limit': '1'}
    )
    try:
        payload = _fetch_json(url)
    except Exception:
        return f'https://music.apple.com/us/search?term={urllib.parse.quote_plus(query)}'

    results = payload.get('results') if isinstance(payload, dict) else None
    if not results:
        return f'https://music.apple.com/us/search?term={urllib.parse.quote_plus(query)}'

    track_url = str(results[0].get('trackViewUrl') or results[0].get('collectionViewUrl') or '').strip()
    if not track_url:
        return f'https://music.apple.com/us/search?term={urllib.parse.quote_plus(query)}'
    return f'music:{track_url}'


def _resolve_media_target(platform: str, query: str) -> tuple[str, str]:
    encoded = urllib.parse.quote_plus(query)

    if platform == 'spotify':
        return f"spotify:search:{urllib.parse.quote(query)}", 'Opened the installed Spotify app search. Direct autoplay depends on Spotify resolving the query inside your signed-in app session.'
    if platform == 'apple_music':
        return _resolve_apple_music_target(query), 'Opened Apple Music with the closest matching track or search result available from Apple.'
    if platform == 'youtube':
        return _resolve_youtube_watch_url(query), 'Opened the top YouTube match and requested autoplay when available.'
    if platform == 'netflix':
        return f'https://www.netflix.com/search?q={encoded}', 'Opened Netflix search in your default browser.'
    if platform == 'prime_video':
        return f'https://www.primevideo.com/search/ref=atv_nb_sr?phrase={encoded}', 'Opened Prime Video search in your default browser.'
    if platform == 'amazon_music':
        return f'https://music.amazon.com/search/{encoded}', 'Opened Amazon Music search in your default browser.'
    if platform == 'disney_plus':
        return f'https://www.disneyplus.com/search/{encoded}', 'Opened Disney+ search in your default browser.'
    if platform == 'hotstar':
        return f'https://www.hotstar.com/in/search?q={encoded}', 'Opened Hotstar search in your default browser.'
    if platform == 'jio_cinema':
        return f'https://www.jiocinema.com/search/{encoded}', 'Opened JioCinema search in your default browser.'
    raise ValueError('Unsupported media platform.')


def _resolve_media_home_target(platform: str) -> tuple[str, str]:
    if platform == 'spotify':
        return 'spotify:', 'Opened the Spotify app on this PC.'
    if platform == 'apple_music':
        return 'https://music.apple.com/', 'Opened Apple Music in your default browser.'
    if platform == 'youtube':
        return 'https://www.youtube.com/', 'Opened YouTube in your default browser.'
    if platform == 'netflix':
        return 'https://www.netflix.com/browse', 'Opened Netflix in your default browser.'
    if platform == 'prime_video':
        return 'https://www.primevideo.com/', 'Opened Prime Video in your default browser.'
    if platform == 'amazon_music':
        return 'https://music.amazon.com/', 'Opened Amazon Music in your default browser.'
    if platform == 'disney_plus':
        return 'https://www.disneyplus.com/', 'Opened Disney+ in your default browser.'
    if platform == 'hotstar':
        return 'https://www.hotstar.com/in', 'Opened Hotstar in your default browser.'
    if platform == 'jio_cinema':
        return 'https://www.jiocinema.com/', 'Opened JioCinema in your default browser.'
    raise ValueError('Unsupported media platform.')


def _website_search_url(query: str) -> str:
    search = urllib.parse.quote_plus(f'{query} official website')
    return f'https://www.google.com/search?q={search}'


def _christitus_winutil_script() -> str:
    return 'irm "https://christitus.com/win" | iex'


def normalize_params(action_id: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    params = dict(params or {})

    if get_custom_tool(action_id):
        return {}

    if action_id in {'audio.set_volume', 'display.set_brightness'}:
        percent = _parse_percent(params.get('percent', params.get('value')))
        if percent is None:
            raise ValueError('A percentage from 0 to 100 is required.')
        return {'percent': percent}

    if action_id in {'wireless.set_bluetooth', 'network.set_wifi'}:
        enabled = _parse_enabled_state(params.get('enabled', params.get('state')))
        if enabled is None:
            raise ValueError('State must be on or off.')
        return {'enabled': enabled}

    if action_id == 'audio.toggle_mute':
        raw = params.get('muted', params.get('state', 'toggle'))
        if isinstance(raw, bool):
            return {'muted': raw}
        text = str(raw or '').strip().lower()
        if text in {'mute', 'muted', 'on', 'true', '1'}:
            return {'muted': True}
        if text in {'unmute', 'off', 'false', '0'}:
            return {'muted': False}
        raise ValueError('Mute state must be mute or unmute.')

    if action_id == 'app.open_known':
        app = normalize_known_app_name(params.get('app'))
        if not app:
            raise ValueError('A supported app name is required.')
        return {'app': app}

    if action_id == 'media.open_platform_search':
        platform = normalize_media_platform(params.get('platform'))
        query = str(params.get('query', '')).strip()
        if not platform:
            raise ValueError('A supported media platform is required.')
        if not query:
            raise ValueError('A song, movie, show, or search query is required.')
        return {'platform': platform, 'query': query}

    if action_id == 'media.open_platform_home':
        platform = normalize_media_platform(params.get('platform'))
        if not platform:
            raise ValueError('A supported media platform is required.')
        return {'platform': platform}

    if action_id == 'media.transport':
        command = normalize_media_transport(params.get('command'))
        if not command:
            raise ValueError('A supported media command is required.')
        return {'command': command}

    if action_id == 'web.open_website_search':
        query = str(params.get('query', '')).strip()
        if not query:
            raise ValueError('A website or brand name is required.')
        return {'query': query}

    if action_id == 'web.open_url':
        url = str(params.get('url', '')).strip()
        if not re.match(r'^https?://', url, re.IGNORECASE):
            raise ValueError('A valid http or https URL is required.')

        label = str(params.get('label', '')).strip()
        summary = str(params.get('summary', '')).strip()
        normalized = {'url': url}
        if label:
            normalized['label'] = label
        if summary:
            normalized['summary'] = summary
        return normalized

    if action_id == 'schedule.create_timer':
        seconds = _parse_positive_int(params.get('seconds'))
        if seconds is None:
            raise ValueError('A timer duration in seconds is required.')
        label = str(params.get('label', '')).strip()
        return {'seconds': seconds, 'label': label}

    if action_id == 'schedule.create_alarm':
        time_iso = str(params.get('time_iso', '')).strip()
        if not time_iso:
            raise ValueError('A valid alarm time is required.')
        try:
            datetime.fromisoformat(time_iso)
        except ValueError as exc:
            raise ValueError('Alarm time must use a safe ISO timestamp.') from exc
        label = str(params.get('label', '')).strip()
        return {'time_iso': time_iso, 'label': label}

    if action_id == 'schedule.create_routine':
        label = str(params.get('label', '')).strip()
        schedule_kind = _normalize_schedule_kind(params.get('schedule_kind'))
        time_hhmm = _normalize_hhmm(params.get('time_hhmm'))
        days = _normalize_schedule_days(params.get('days'))
        if schedule_kind == 'weekly' and not days:
            days = ['MON']
        action_id_value = str(params.get('action_id', '')).strip()
        if not action_id_value or action_id_value.startswith('schedule.'):
            raise ValueError('A supported local action is required for the routine.')
        action_params = params.get('action_params') if isinstance(params.get('action_params'), dict) else {}
        prepared_action = public_action(action_id_value, action_params)
        if prepared_action is None:
            raise ValueError('A supported local action is required for the routine.')
        return {
            'label': label,
            'schedule_kind': schedule_kind,
            'time_hhmm': time_hhmm,
            'days': days,
            'action_id': action_id_value,
            'action_params': prepared_action.get('params', {}),
        }

    if action_id == 'schedule.list_entries':
        kind = str(params.get('kind', '')).strip().lower()
        if kind not in {'', 'timer', 'alarm', 'routine'}:
            raise ValueError('Schedule type must be timer, alarm, or routine.')
        return {'kind': kind}

    if action_id == 'schedule.cancel_entry':
        kind = str(params.get('kind', '')).strip().lower()
        if kind not in {'', 'timer', 'alarm', 'routine'}:
            raise ValueError('Schedule type must be timer, alarm, or routine.')
        query = str(params.get('query', '')).strip()
        return {'kind': kind, 'query': query}

    if action_id == 'builder.save_custom_tool':
        tool_id = str(params.get('tool_id', params.get('id', ''))).strip().lower()
        label = str(params.get('label', '')).strip()
        summary = str(params.get('summary', '')).strip()
        kind = str(params.get('kind', '')).strip().lower()
        aliases = _parse_string_list(params.get('aliases'))
        requires_admin = _parse_toggle(params.get('requires_admin'), False)
        risk = str(params.get('risk', 'low')).strip().lower() or 'low'
        normalized: dict[str, Any] = {
            'tool_id': tool_id,
            'label': label,
            'summary': summary,
            'kind': kind,
            'aliases': aliases,
            'requires_admin': requires_admin,
            'risk': risk,
        }
        if kind == 'cmd':
            command = _parse_command_parts(params.get('command'))
            if not command:
                raise ValueError('Custom command tools need a command array.')
            normalized['command'] = command
            return normalized
        if kind == 'powershell':
            script = str(params.get('script', '')).strip()
            if not script:
                raise ValueError('Custom PowerShell tools need a script.')
            normalized['script'] = script
            return normalized
        if kind in {'url', 'uri'}:
            target = str(params.get('target', '')).strip()
            if not target:
                raise ValueError('Custom URL or URI tools need a target.')
            normalized['target'] = target
            return normalized
        raise ValueError('Custom tool kind must be cmd, powershell, uri, or url.')

    if action_id == 'builder.remove_custom_tool':
        query = str(params.get('query', '')).strip()
        if not query:
            raise ValueError('A custom tool name, alias, or id is required.')
        return {'query': query}

    if action_id == 'builder.list_custom_tools':
        return {}

    if action_id == 'improvement.save_item':
        item_id = str(params.get('item_id', params.get('id', ''))).strip().lower()
        query = str(params.get('query', '')).strip()
        title = str(params.get('title', '')).strip()
        summary = str(params.get('summary', '')).strip()
        priority = str(params.get('priority', 'medium')).strip().lower() or 'medium'
        status = str(params.get('status', 'planned')).strip().lower() or 'planned'
        tags = _parse_string_list(params.get('tags'))
        suggested_changes = _parse_string_list(params.get('suggested_changes'))
        source = str(params.get('source', 'manual')).strip() or 'manual'
        feedback_count = int(params.get('feedback_count', 0) or 0)
        feedback_increment = int(params.get('feedback_increment', 0) or 0)
        last_feedback_at = str(params.get('last_feedback_at', '')).strip()
        return {
            'item_id': item_id,
            'query': query,
            'title': title,
            'summary': summary,
            'priority': priority,
            'status': status,
            'tags': tags,
            'source': source,
            'suggested_changes': suggested_changes,
            'feedback_count': feedback_count,
            'feedback_increment': feedback_increment,
            'last_feedback_at': last_feedback_at,
        }

    if action_id == 'improvement.remove_item':
        query = str(params.get('query', '')).strip()
        if not query:
            raise ValueError('A self-improvement title or id is required.')
        return {'query': query}

    if action_id == 'improvement.list_items':
        status = str(params.get('status', '')).strip().lower()
        if status not in {'', 'planned', 'active', 'done', 'dismissed'}:
            raise ValueError('Improvement status must be planned, active, done, or dismissed.')
        return {'status': status}

    if action_id == 'improvement.update_status':
        query = str(params.get('query', '')).strip()
        status = str(params.get('status', '')).strip().lower()
        if not query:
            raise ValueError('A self-improvement title or id is required.')
        if status not in {'planned', 'active', 'done', 'dismissed'}:
            raise ValueError('Improvement status must be planned, active, done, or dismissed.')
        return {'query': query, 'status': status}

    if action_id == 'runtime.install_package':
        runtime_key = str(params.get('runtime', '')).strip().lower()
        if runtime_key not in RUNTIME_INSTALLERS:
            raise ValueError('A supported runtime is required.')
        version = _extract_version_token(params.get('version', ''))
        defaults = _runtime_option_defaults(runtime_key)
        fields = _runtime_option_fields(runtime_key)
        field_keys = {str(field['key']) for field in fields}
        keep_existing = _parse_keep_existing(_get_param_value(params, 'keep_existing', defaults.get('keep_existing', False)))
        normalized = {'runtime': runtime_key}
        if version:
            normalized['version'] = version
        if 'keep_existing' in field_keys:
            normalized['keep_existing'] = keep_existing
        if runtime_key == 'python':
            family = str(_get_param_value(params, 'family', _python_family_from_version(version, '3.13')) or _python_family_from_version(version, '3.13')).strip()
            if not re.match(r'^\d+\.\d+$', family):
                family = '3.13'
            normalized.update({
                'family': family,
                'add_to_path': _parse_toggle(_get_param_value(params, 'add_to_path', defaults['add_to_path']), defaults['add_to_path']),
                'install_all_users': _parse_toggle(_get_param_value(params, 'install_all_users', defaults['install_all_users']), defaults['install_all_users']),
                'associate_files': _parse_toggle(_get_param_value(params, 'associate_files', defaults['associate_files']), defaults['associate_files']),
                'shortcuts': _parse_toggle(_get_param_value(params, 'shortcuts', defaults['shortcuts']), defaults['shortcuts']),
                'include_debug': _parse_toggle(_get_param_value(params, 'include_debug', defaults['include_debug']), defaults['include_debug']),
                'include_symbols': _parse_toggle(_get_param_value(params, 'include_symbols', defaults['include_symbols']), defaults['include_symbols']),
                'include_launcher': _parse_toggle(_get_param_value(params, 'include_launcher', defaults['include_launcher']), defaults['include_launcher']),
                'launcher_all_users': _parse_toggle(_get_param_value(params, 'launcher_all_users', defaults['launcher_all_users']), defaults['launcher_all_users']),
                'compile_all': _parse_toggle(_get_param_value(params, 'compile_all', defaults['compile_all']), defaults['compile_all']),
            })
            return normalized
        for field in fields:
            field_key = str(field['key'])
            if field_key == 'keep_existing':
                continue
            normalized[field_key] = _parse_toggle(_get_param_value(params, field_key, defaults.get(field_key, False)), bool(defaults.get(field_key, False)))
        return normalized

    return {}


def get_action(action_id: str) -> dict[str, Any] | None:
    action = ACTION_LIBRARY.get(action_id)
    if action:
        return dict(action)
    custom = get_custom_tool(action_id)
    return dict(custom) if custom else None


def _render_label(action_id: str, params: dict[str, Any]) -> str | None:
    if action_id == 'audio.set_volume':
        return f"Set volume to {params['percent']}%"
    if action_id == 'display.set_brightness':
        return f"Set brightness to {params['percent']}%"
    if action_id == 'wireless.set_bluetooth':
        return 'Turn Bluetooth on' if params['enabled'] else 'Turn Bluetooth off'
    if action_id == 'network.set_wifi':
        return 'Turn Wi-Fi on' if params['enabled'] else 'Turn Wi-Fi off'
    if action_id == 'audio.toggle_mute':
        return 'Mute system volume' if params['muted'] else 'Unmute system volume'
    if action_id == 'app.open_known':
        return f"Open {KNOWN_APPS[params['app']]['label']}"
    if action_id == 'media.open_platform_search':
        return f"Play on {_media_platform_label(params['platform'])}"
    if action_id == 'media.open_platform_home':
        return f"Open {_media_platform_label(params['platform'])}"
    if action_id == 'media.transport':
        return _media_transport_label(params['command'])
    if action_id == 'web.open_website_search':
        return f"Open {params['query']} website"
    if action_id == 'web.open_url':
        return params.get('label') or 'Open link'
    if action_id == 'schedule.create_timer':
        label = str(params.get('label') or 'Timer').strip()
        lowered = label.lower()
        if lowered == 'timer':
            return "Start timer"
        if "timer" in lowered:
            return f"Start {label}"
        return f"Start {label} timer"
    if action_id == 'schedule.create_alarm':
        label = str(params.get('label') or 'Alarm').strip()
        lowered = label.lower()
        if lowered == 'alarm':
            return "Set alarm"
        if "alarm" in lowered:
            return f"Set {label}"
        return f"Set {label} alarm"
    if action_id == 'schedule.create_routine':
        label = str(params.get('label') or 'Routine').strip()
        return f"Create routine: {label}"
    if action_id == 'schedule.list_entries':
        kind = str(params.get('kind') or '').strip()
        return f"Show {kind}s" if kind else 'Show timers, alarms, and routines'
    if action_id == 'schedule.cancel_entry':
        kind = str(params.get('kind') or 'automation').strip()
        return f"Cancel {kind}"
    if action_id == 'builder.save_custom_tool':
        label = str(params.get('label') or 'custom tool').strip()
        return f"Save {label}"
    if action_id == 'builder.remove_custom_tool':
        return f"Remove {params.get('query') or 'custom tool'}"
    if action_id == 'builder.list_custom_tools':
        return "Show custom tools"
    if action_id == 'improvement.save_item':
        title = str(params.get('title') or 'self-improvement').strip()
        return f"Save improvement: {title}"
    if action_id == 'improvement.remove_item':
        return f"Remove improvement: {params.get('query') or 'selected item'}"
    if action_id == 'improvement.list_items':
        status = str(params.get('status') or '').strip()
        return f"Show {status} improvements" if status else "Show self-improvement backlog"
    if action_id == 'improvement.update_status':
        return f"Mark improvement {params.get('status') or 'updated'}"
    if action_id == 'runtime.install_package':
        label = RUNTIME_INSTALLERS[params['runtime']]['label']
        version = str(params.get('version') or '').strip()
        if params['runtime'] == 'python':
            family = str(params.get('family') or '').strip()
            if version:
                return f"Install {label} {version}"
            if family:
                return f"Manage {label} {family}"
        if version:
            return f"Install {label} {version}"
        return f"Install {label}"
    return None


def _render_summary(action_id: str, params: dict[str, Any]) -> str | None:
    if action_id == 'audio.set_volume':
        return f"Set the Windows master volume to {params['percent']}%."
    if action_id == 'display.set_brightness':
        return f"Set display brightness to {params['percent']}% on supported devices."
    if action_id == 'wireless.set_bluetooth':
        return 'Turn Bluetooth on for detected adapters. This may reconnect Bluetooth accessories.' if params['enabled'] else 'Turn Bluetooth off for detected adapters. This may disconnect Bluetooth accessories.'
    if action_id == 'network.set_wifi':
        return 'Turn Wi-Fi on for detected wireless adapters.' if params['enabled'] else 'Turn Wi-Fi off for detected wireless adapters and disconnect this PC from Wi-Fi.'
    if action_id == 'audio.toggle_mute':
        return 'Mute the Windows master volume.' if params['muted'] else 'Unmute the Windows master volume.'
    if action_id == 'app.open_known':
        return f"Open {KNOWN_APPS[params['app']]['label']} on this PC."
    if action_id == 'media.open_platform_search':
        return f"Open {_media_platform_label(params['platform'])} for {params['query']}."
    if action_id == 'media.open_platform_home':
        return f"Open {_media_platform_label(params['platform'])} on this PC or in the default browser."
    if action_id == 'media.transport':
        if params['command'] in {'play', 'pause'}:
            return 'Send the system play/pause media key to the active player, just like a headset or touchpad media gesture.'
        return f"Send the system {params['command']} media key to the active player."
    if action_id == 'web.open_website_search':
        return f"Search the web for the official {params['query']} website in the default browser."
    if action_id == 'web.open_url':
        return params.get('summary') or f"Open {params['url']} in the default browser."
    if action_id == 'schedule.create_timer':
        label = str(params.get('label') or 'Timer').strip()
        if label.lower() == 'timer':
            return f"Start a local countdown timer for {params['seconds']} seconds and alert you when it finishes."
        return f"Start a local countdown timer for {params['seconds']} seconds and alert you when {label} finishes."
    if action_id == 'schedule.create_alarm':
        label = str(params.get('label') or 'Alarm').strip()
        if label.lower() == 'alarm':
            return "Set a local alarm for the requested time."
        return f"Set a local alarm named {label} for the requested time."
    if action_id == 'schedule.create_routine':
        label = str(params.get('label') or 'Routine').strip()
        days = params.get('days') or []
        schedule_kind = str(params.get('schedule_kind') or 'daily')
        day_text = ", ".join(days) if days else 'every day'
        if schedule_kind == 'weekly':
            return f"Create a weekly routine named {label} that runs on {day_text} at {params['time_hhmm']}."
        return f"Create a daily routine named {label} that runs at {params['time_hhmm']}."
    if action_id == 'schedule.list_entries':
        kind = str(params.get('kind') or '').strip()
        return f"Show the current {kind}s created through the assistant." if kind else 'Show the current timers, alarms, and routines created through the assistant.'
    if action_id == 'schedule.cancel_entry':
        kind = str(params.get('kind') or 'automation').strip()
        return f"Cancel the selected {kind} created through the assistant."
    if action_id == 'builder.save_custom_tool':
        label = str(params.get('label') or 'custom tool').strip()
        kind = str(params.get('kind') or 'tool').strip()
        return f"Create or update the custom {kind} tool '{label}' so the assistant can use it right away."
    if action_id == 'builder.remove_custom_tool':
        return f"Remove the custom tool matching {params.get('query') or 'the requested name'}."
    if action_id == 'builder.list_custom_tools':
        return "Show the custom tools that were added to the assistant at runtime."
    if action_id == 'improvement.save_item':
        title = str(params.get('title') or 'self-improvement').strip()
        summary = str(params.get('summary') or '').strip()
        if summary:
            return f"Create or update the self-improvement item '{title}' so the assistant keeps learning from it. {summary}"
        return f"Create or update the self-improvement item '{title}' so the assistant keeps learning from it."
    if action_id == 'improvement.remove_item':
        return f"Remove the self-improvement item matching {params.get('query') or 'the requested name'}."
    if action_id == 'improvement.list_items':
        status = str(params.get('status') or '').strip()
        return f"Show the {status} self-improvement items in the assistant backlog." if status else "Show the assistant self-improvement backlog."
    if action_id == 'improvement.update_status':
        return f"Mark the requested self-improvement item as {params.get('status') or 'updated'}."
    if action_id == 'runtime.install_package':
        label = RUNTIME_INSTALLERS[params['runtime']]['label']
        version = str(params.get('version') or '').strip()
        keep_existing = bool(params.get('keep_existing'))
        version_text = f" version {version}" if version else " the latest available version"
        if params['runtime'] == 'python':
            family = str(params.get('family') or '').strip()
            target_text = f"Python {version}" if version else (f"Python {family}" if family else label)
            if keep_existing:
                return (
                    f"Install {target_text} with the official Python installer options, keep the current runtime when possible, "
                    "prepend the new install to PATH, and preserve file associations and launcher support."
                )
            return (
                f"Install or switch to {target_text} with the official Python installer options, "
                "prepend it to PATH, and keep the useful extras like file associations and launcher support enabled."
            )
        if keep_existing:
            return f"Install {label}{version_text} and try to keep the current install alongside it when the package supports side-by-side versions."
        return f"Install or update {label}{version_text} using winget first, then Chocolatey if needed."
    return None


def command_preview(action_id: str, params: dict[str, Any] | None = None) -> dict[str, str] | None:
    try:
        _action, runtime = _build_runtime_action(action_id, params or {})
    except Exception:
        return None

    if runtime['kind'] == 'cmd':
        return {
            'shell': 'cmd',
            'command': ' '.join(_quote_arg(part) for part in runtime['command']),
        }
    if runtime['kind'] == 'powershell':
        script = str(runtime.get('script') or '').strip()
        if not script:
            return None
        return {'shell': 'powershell', 'command': script}
    if runtime['kind'] in {'uri', 'url', 'media'}:
        return {'shell': runtime['kind'], 'command': str(runtime.get('target') or '')}
    return None


def public_action(action_id: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    action = get_action(action_id)
    if not action:
        return None

    normalized_params = normalize_params(action_id, params) if action.get('parameter_fields') else {}
    label = _render_label(action_id, normalized_params) or action['label']
    summary = _render_summary(action_id, normalized_params) or action['summary']
    return {
        'id': action['id'],
        'label': label,
        'summary': summary,
        'kind': action['kind'],
        'requires_admin': action['requires_admin'],
        'risk': action['risk'],
        'params': normalized_params,
    }


def catalog_for_prompt() -> str:
    rows = []
    for action in ACTION_LIBRARY.values():
        params = ''
        if action.get('parameter_fields'):
            params = ' | params=' + ','.join(action['parameter_fields'])
        rows.append(
            f"- {action['id']}: {action['label']} | risk={action['risk']} | admin={str(action['requires_admin']).lower()}{params} | {action['summary']}"
        )
    rows.extend(custom_tool_prompt_rows())
    return '\n'.join(rows)


def _open_target(target: str) -> dict[str, Any]:
    os.startfile(target)
    return {
        'executed': True,
        'status': 'opened',
        'output': f'Opened {target}',
        'exit_code': 0,
        'admin_requested': False,
    }


def _send_media_transport(command: str) -> dict[str, Any]:
    vk = MEDIA_TRANSPORT_KEYS.get(command)
    if vk is None:
        raise RuntimeError(f'Unsupported media transport command: {command}')

    user32 = ctypes.windll.user32
    keyup = 0x0002
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, keyup, 0)

    if command == 'pause':
        output = 'Sent the system Play/Pause media key to pause the current player when supported.'
    elif command == 'play':
        output = 'Sent the system Play/Pause media key to resume the current player when supported.'
    elif command == 'next':
        output = 'Sent the system Next Track media key to the current player.'
    else:
        output = 'Sent the system Previous Track media key to the current player.'

    return {
        'executed': True,
        'status': 'completed',
        'output': output,
        'exit_code': 0,
        'admin_requested': False,
    }


def _quote_arg(arg: str) -> str:
    if ' ' in arg or '"' in arg:
        return '"' + arg.replace('"', '\\"') + '"'
    return arg


def _powershell_single(value: str) -> str:
    return "'" + str(value or "").replace("'", "''") + "'"


def _powershell_array(values: list[str]) -> str:
    return "@(" + ", ".join(_powershell_single(value) for value in values) + ")"


def _scheduled_runtime_script(runtime: dict[str, Any]) -> str | None:
    kind = str(runtime.get('kind') or '').strip().lower()
    if kind in {'uri', 'url', 'media'}:
        target = str(runtime.get('target') or '').strip()
        if not target:
            return None
        return f'Start-Process {_powershell_single(target)}'
    if kind == 'powershell':
        return str(runtime.get('script') or '').strip() or None
    if kind == 'cmd':
        command = [str(part) for part in runtime.get('command', [])]
        if not command:
            return None
        if len(command) == 1:
            return f'& {_powershell_single(command[0])}'
        return (
            f"$cmd = {_powershell_array(command)}\n"
            "& $cmd[0] @($cmd[1..($cmd.Length-1)])"
        )
    return None


def _run_cmd(command: list[str], as_admin: bool) -> dict[str, Any]:
    if as_admin:
        exe = command[0]
        args = ' '.join(_quote_arg(part) for part in command[1:])
        launcher = [
            'powershell',
            '-NoProfile',
            '-Command',
            f"Start-Process -FilePath '{exe}' -Verb RunAs -ArgumentList '{args}'",
        ]
        subprocess.run(launcher, capture_output=True, text=True, timeout=20, check=False)
        return {
            'executed': True,
            'status': 'admin_requested',
            'output': 'Requested elevated execution. Approve the UAC prompt if Windows shows it.',
            'exit_code': 0,
            'admin_requested': True,
        }

    result = subprocess.run(command, capture_output=True, text=True, timeout=90, check=False)
    output = (result.stdout or result.stderr or '').strip() or 'Command completed.'
    return {
        'executed': True,
        'status': 'completed' if result.returncode == 0 else 'failed',
        'output': output[:1200],
        'exit_code': result.returncode,
        'admin_requested': False,
    }


def _run_powershell(script: str, as_admin: bool) -> dict[str, Any]:
    if as_admin:
        quoted = script.replace("'", "''")
        launcher = [
            'powershell',
            '-NoProfile',
            '-Command',
            f"Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command {quoted}'",
        ]
        subprocess.run(launcher, capture_output=True, text=True, timeout=20, check=False)
        return {
            'executed': True,
            'status': 'admin_requested',
            'output': 'Requested elevated PowerShell execution. Approve the UAC prompt if Windows shows it.',
            'exit_code': 0,
            'admin_requested': True,
        }

    result = subprocess.run(
        ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    output = (result.stdout or result.stderr or '').strip() or 'PowerShell command completed.'
    return {
        'executed': True,
        'status': 'completed' if result.returncode == 0 else 'failed',
        'output': output[:1200],
        'exit_code': result.returncode,
        'admin_requested': False,
    }


def _build_runtime_action(action_id: str, params: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    action = get_action(action_id)
    if not action:
        raise ValueError('Unknown action id.')

    public = public_action(action_id, params)
    assert public is not None

    if action.get('is_custom_tool'):
        kind = str(action.get('kind') or '').strip().lower()
        if kind == 'cmd':
            return public, {'kind': 'cmd', 'command': list(action.get('command') or [])}
        if kind == 'powershell':
            return public, {'kind': 'powershell', 'script': str(action.get('script') or '')}
        if kind in {'uri', 'url'}:
            return public, {'kind': kind, 'target': str(action.get('target') or '')}
        raise ValueError('Unsupported custom tool kind.')

    if action_id == 'audio.set_volume':
        return public, {'kind': 'python', 'callable': 'set_volume', 'percent': public['params']['percent']}
    if action_id == 'audio.toggle_mute':
        return public, {'kind': 'python', 'callable': 'set_mute', 'muted': public['params']['muted']}
    if action_id == 'display.set_brightness':
        return public, {'kind': 'powershell', 'script': _brightness_script(public['params']['percent'])}
    if action_id == 'wireless.set_bluetooth':
        return public, {'kind': 'powershell', 'script': _bluetooth_script(public['params']['enabled'])}
    if action_id == 'network.set_wifi':
        return public, {'kind': 'powershell', 'script': _wifi_script(public['params']['enabled'])}
    if action_id == 'privacy.enable_camera_access':
        return public, {'kind': 'powershell', 'script': _privacy_capability_script('webcam', 'privacy-webcam', 'Camera')}
    if action_id == 'privacy.enable_microphone_access':
        return public, {'kind': 'powershell', 'script': _privacy_capability_script('microphone', 'privacy-microphone', 'Microphone')}
    if action_id == 'driver.start_windows_update_scan':
        return public, {'kind': 'powershell', 'script': _windows_update_scan_script()}
    if action_id == 'driver.install_windows_updates':
        return public, {'kind': 'powershell', 'script': _windows_update_scan_script(install=True)}
    if action_id == 'app.open_known':
        app = KNOWN_APPS[public['params']['app']]
        return public, dict(app)
    if action_id == 'media.open_platform_search':
        target, message = _resolve_media_target(public['params']['platform'], public['params']['query'])
        return public, {'kind': 'media', 'target': target, 'message': message}
    if action_id == 'media.open_platform_home':
        target, message = _resolve_media_home_target(public['params']['platform'])
        return public, {'kind': 'media', 'target': target, 'message': message}
    if action_id == 'media.transport':
        return public, {'kind': 'python', 'callable': 'media_transport', 'command': public['params']['command']}
    if action_id == 'web.open_website_search':
        return public, {'kind': 'url', 'target': _website_search_url(public['params']['query'])}
    if action_id == 'web.open_url':
        return public, {'kind': 'url', 'target': public['params']['url']}
    if action_id == 'schedule.create_timer':
        return public, {
            'kind': 'python',
            'callable': 'create_timer',
            'seconds': public['params']['seconds'],
            'label': public['params'].get('label', ''),
        }
    if action_id == 'schedule.create_alarm':
        return public, {
            'kind': 'python',
            'callable': 'create_alarm',
            'time_iso': public['params']['time_iso'],
            'label': public['params'].get('label', ''),
        }
    if action_id == 'schedule.create_routine':
        scheduled_public, scheduled_runtime = _build_runtime_action(public['params']['action_id'], public['params'].get('action_params', {}))
        if scheduled_public.get('requires_admin'):
            raise ValueError('That routine target needs Windows elevation when it runs, so it cannot be scheduled unattended yet.')
        script_body = _scheduled_runtime_script(scheduled_runtime)
        if not script_body:
            raise ValueError('That routine target cannot be scheduled yet. Try opening an app, site, or settings page instead.')
        return public, {
            'kind': 'python',
            'callable': 'create_routine',
            'label': public['params'].get('label', ''),
            'schedule_kind': public['params']['schedule_kind'],
            'time_hhmm': public['params']['time_hhmm'],
            'days': public['params'].get('days', []),
            'action_label': scheduled_public['label'],
            'script_body': script_body,
        }
    if action_id == 'schedule.list_entries':
        return public, {
            'kind': 'python',
            'callable': 'list_entries',
            'schedule_kind': public['params'].get('kind', ''),
        }
    if action_id == 'schedule.cancel_entry':
        return public, {
            'kind': 'python',
            'callable': 'cancel_entry',
            'schedule_kind': public['params'].get('kind', ''),
            'query': public['params'].get('query', ''),
        }
    if action_id == 'builder.save_custom_tool':
        return public, {
            'kind': 'python',
            'callable': 'save_custom_tool',
            'tool': public['params'],
        }
    if action_id == 'builder.remove_custom_tool':
        return public, {
            'kind': 'python',
            'callable': 'remove_custom_tool',
            'query': public['params']['query'],
        }
    if action_id == 'builder.list_custom_tools':
        return public, {
            'kind': 'python',
            'callable': 'list_custom_tools',
        }
    if action_id == 'improvement.save_item':
        return public, {
            'kind': 'python',
            'callable': 'save_self_improvement',
            'item': public['params'],
        }
    if action_id == 'improvement.remove_item':
        return public, {
            'kind': 'python',
            'callable': 'remove_self_improvement',
            'query': public['params']['query'],
        }
    if action_id == 'improvement.list_items':
        return public, {
            'kind': 'python',
            'callable': 'list_self_improvements',
            'status': public['params'].get('status', ''),
        }
    if action_id == 'improvement.update_status':
        return public, {
            'kind': 'python',
            'callable': 'update_self_improvement_status',
            'query': public['params']['query'],
            'status': public['params']['status'],
        }
    if action_id == 'tool.run_christitus_winutil':
        return public, {'kind': 'powershell', 'script': _christitus_winutil_script()}
    if action_id == 'runtime.install_package':
        return public, {
            'kind': 'powershell',
            'script': _runtime_install_script(public['params']['runtime'], public['params']),
        }
    if action['kind'] in {'uri', 'url'}:
        return public, {'kind': action['kind'], 'target': action['target']}
    return public, {'kind': 'cmd', 'command': list(action['command'])}


def execute_action(action_id: str, *, approved: bool, as_admin: bool = False, params: dict[str, Any] | None = None) -> dict[str, Any]:
    if not approved:
        return {
            'executed': False,
            'status': 'blocked',
            'output': 'User approval is required before any local action can run.',
            'exit_code': None,
            'admin_requested': False,
            'action': public_action(action_id, params),
        }

    try:
        action, runtime = _build_runtime_action(action_id, params or {})
    except Exception as exc:
        return {
            'executed': False,
            'status': 'blocked',
            'output': f'Action could not be prepared safely: {exc}',
            'exit_code': None,
            'admin_requested': False,
            'action': public_action(action_id, params),
        }

    effective_admin = bool(as_admin or action['requires_admin'])

    try:
        if runtime['kind'] in {'uri', 'url'}:
            result = _open_target(runtime['target'])
        elif runtime['kind'] == 'media':
            result = _open_target(runtime['target'])
            result['output'] = f"{runtime.get('message', 'Opened the requested media target.')} Target: {runtime['target']}"
        elif runtime['kind'] == 'python':
            if runtime['callable'] == 'set_volume':
                result = _set_master_volume(int(runtime['percent']))
            elif runtime['callable'] == 'set_mute':
                result = _set_master_mute(bool(runtime['muted']))
            elif runtime['callable'] == 'media_transport':
                result = _send_media_transport(str(runtime['command']))
            elif runtime['callable'] == 'create_timer':
                scheduled = create_timer(int(runtime['seconds']), str(runtime.get('label') or ''))
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': scheduled['message'],
                    'exit_code': 0,
                    'admin_requested': False,
                    'schedule_entry': scheduled['entry'],
                }
            elif runtime['callable'] == 'create_alarm':
                scheduled = create_alarm(str(runtime['time_iso']), str(runtime.get('label') or ''))
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': scheduled['message'],
                    'exit_code': 0,
                    'admin_requested': False,
                    'schedule_entry': scheduled['entry'],
                }
            elif runtime['callable'] == 'create_routine':
                scheduled = create_routine(
                    label=str(runtime.get('label') or ''),
                    schedule_kind=str(runtime.get('schedule_kind') or 'daily'),
                    time_hhmm=str(runtime.get('time_hhmm') or ''),
                    days=list(runtime.get('days') or []),
                    script_body=str(runtime.get('script_body') or ''),
                    action_label=str(runtime.get('action_label') or 'Routine action'),
                )
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': scheduled['message'],
                    'exit_code': 0,
                    'admin_requested': False,
                    'schedule_entry': scheduled['entry'],
                }
            elif runtime['callable'] == 'list_entries':
                payload = list_automations(str(runtime.get('schedule_kind') or ''))
                entries = list(payload.get('entries') or [])
                if not entries:
                    output = 'No matching timers, alarms, or routines are scheduled right now.'
                else:
                    lines = []
                    for entry in entries[:8]:
                        kind = str(entry.get('kind') or 'automation').title()
                        label = str(entry.get('label') or entry.get('id') or kind)
                        if entry.get('kind') == 'routine':
                            schedule_kind = str(entry.get('schedule_kind') or 'daily')
                            if schedule_kind == 'weekly':
                                when = f"weekly on {', '.join(entry.get('days') or [])} at {entry.get('time_hhmm') or ''}".strip()
                            else:
                                when = f"daily at {entry.get('time_hhmm') or ''}".strip()
                        else:
                            when = str(entry.get('target_at') or '').strip()
                        lines.append(f"{kind}: {label}" + (f" ({when})" if when else ""))
                    output = "Scheduled entries:\n" + "\n".join(lines)
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': output,
                    'exit_code': 0,
                    'admin_requested': False,
                }
            elif runtime['callable'] == 'cancel_entry':
                cancelled = cancel_automation(
                    str(runtime.get('schedule_kind') or ''),
                    str(runtime.get('query') or ''),
                )
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': cancelled['message'],
                    'exit_code': 0,
                    'admin_requested': False,
                    'schedule_entry': cancelled['entry'],
                }
            elif runtime['callable'] == 'save_custom_tool':
                saved = save_custom_tool(dict(runtime.get('tool') or {}))
                alias_text = ", ".join(saved.get('aliases') or [])
                output = f"Saved custom tool '{saved['label']}' ({saved['id']})."
                if alias_text:
                    output += f" Triggers: {alias_text}."
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': output,
                    'exit_code': 0,
                    'admin_requested': False,
                    'custom_tool': saved,
                }
            elif runtime['callable'] == 'remove_custom_tool':
                removed = delete_custom_tool(str(runtime.get('query') or ''))
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': f"Removed custom tool '{removed.get('label') or removed.get('id')}'.",
                    'exit_code': 0,
                    'admin_requested': False,
                    'custom_tool': removed,
                }
            elif runtime['callable'] == 'list_custom_tools':
                tools = list_custom_tools()
                if not tools:
                    output = 'No custom tools are saved right now.'
                else:
                    lines = []
                    for tool in tools[:20]:
                        aliases = ", ".join(tool.get('aliases') or [])
                        suffix = f" | aliases: {aliases}" if aliases else ""
                        lines.append(f"{tool.get('label')} ({tool.get('id')}) [{tool.get('kind')}]{suffix}")
                    output = "Custom tools:\n" + "\n".join(lines)
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': output,
                    'exit_code': 0,
                    'admin_requested': False,
                }
            elif runtime['callable'] == 'save_self_improvement':
                saved = save_self_improvement(dict(runtime.get('item') or {}))
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': f"Saved self-improvement '{saved.get('title')}' ({saved.get('status')}, priority {saved.get('priority')}).",
                    'exit_code': 0,
                    'admin_requested': False,
                    'improvement': saved,
                }
            elif runtime['callable'] == 'remove_self_improvement':
                removed = delete_self_improvement(str(runtime.get('query') or ''))
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': f"Removed self-improvement '{removed.get('title') or removed.get('id')}'.",
                    'exit_code': 0,
                    'admin_requested': False,
                    'improvement': removed,
                }
            elif runtime['callable'] == 'list_self_improvements':
                items = list_self_improvements(str(runtime.get('status') or ''), limit=50)
                if not items:
                    output = 'No self-improvement items are saved right now.'
                else:
                    lines = []
                    for item in items[:20]:
                        tags = ", ".join(item.get('tags') or [])
                        suffix = f" | tags: {tags}" if tags else ""
                        lines.append(
                            f"{item.get('title')} ({item.get('id')}) [{item.get('status')}, priority {item.get('priority')}]{suffix}"
                        )
                    output = "Self-improvement backlog:\n" + "\n".join(lines)
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': output,
                    'exit_code': 0,
                    'admin_requested': False,
                }
            elif runtime['callable'] == 'update_self_improvement_status':
                saved = update_self_improvement_status(
                    str(runtime.get('query') or ''),
                    str(runtime.get('status') or ''),
                )
                result = {
                    'executed': True,
                    'status': 'completed',
                    'output': f"Marked self-improvement '{saved.get('title')}' as {saved.get('status')}.",
                    'exit_code': 0,
                    'admin_requested': False,
                    'improvement': saved,
                }
            else:
                raise RuntimeError(f"Unsupported local action callable: {runtime['callable']}")
        elif runtime['kind'] == 'powershell':
            result = _run_powershell(runtime['script'], effective_admin)
        else:
            result = _run_cmd(list(runtime['command']), effective_admin)
    except Exception as exc:
        result = {
            'executed': False,
            'status': 'failed',
            'output': f'Action failed: {exc}',
            'exit_code': None,
            'admin_requested': effective_admin,
        }

    result['action'] = action
    return result


