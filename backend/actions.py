from __future__ import annotations

import os
import re
import subprocess
import urllib.parse
import urllib.request
import json
from typing import Any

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
}

KNOWN_APPS: dict[str, dict[str, Any]] = {
    "settings": {"label": "Settings", "kind": "uri", "target": "ms-settings:"},
    "task manager": {"label": "Task Manager", "kind": "cmd", "command": ["cmd", "/c", "start", "", "taskmgr"]},
    "notepad": {"label": "Notepad", "kind": "cmd", "command": ["cmd", "/c", "start", "", "notepad"]},
    "calculator": {"label": "Calculator", "kind": "cmd", "command": ["cmd", "/c", "start", "", "calc"]},
    "camera": {"label": "Camera", "kind": "uri", "target": "microsoft.windows.camera:"},
    "camera settings": {"label": "Camera Privacy Settings", "kind": "uri", "target": "ms-settings:privacy-webcam"},
    "microphone settings": {"label": "Microphone Privacy Settings", "kind": "uri", "target": "ms-settings:privacy-microphone"},
    "file explorer": {"label": "File Explorer", "kind": "cmd", "command": ["cmd", "/c", "start", "", "explorer"]},
    "explorer": {"label": "File Explorer", "kind": "cmd", "command": ["cmd", "/c", "start", "", "explorer"]},
    "command prompt": {"label": "Command Prompt", "kind": "cmd", "command": ["cmd", "/c", "start", "", "cmd"]},
    "cmd": {"label": "Command Prompt", "kind": "cmd", "command": ["cmd", "/c", "start", "", "cmd"]},
    "powershell": {"label": "PowerShell", "kind": "cmd", "command": ["cmd", "/c", "start", "", "powershell"]},
    "device manager": {"label": "Device Manager", "kind": "cmd", "command": ["cmd", "/c", "start", "", "devmgmt.msc"]},
    "control panel": {"label": "Control Panel", "kind": "cmd", "command": ["cmd", "/c", "start", "", "control"]},
}

APP_ALIASES = {
    "calc": "calculator",
    "calculator": "calculator",
    "camera": "camera",
    "camera app": "camera",
    "camera settings": "camera settings",
    "camera privacy settings": "camera settings",
    "webcam settings": "camera settings",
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


def normalize_known_app_name(value: Any) -> str | None:
    text = str(value or '').strip().lower()
    if not text:
        return None
    return APP_ALIASES.get(text)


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
    for alias in sorted(MEDIA_PLATFORM_ALIASES, key=len, reverse=True):
        if text == alias:
            return MEDIA_PLATFORM_ALIASES[alias]
    return None


def _media_platform_label(platform: str) -> str:
    return MEDIA_PLATFORM_LABELS.get(platform, platform.replace('_', ' ').title())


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


def normalize_params(action_id: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    params = dict(params or {})

    if action_id in {'audio.set_volume', 'display.set_brightness'}:
        percent = _parse_percent(params.get('percent', params.get('value')))
        if percent is None:
            raise ValueError('A percentage from 0 to 100 is required.')
        return {'percent': percent}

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

    return {}


def get_action(action_id: str) -> dict[str, Any] | None:
    action = ACTION_LIBRARY.get(action_id)
    return dict(action) if action else None


def _render_label(action_id: str, params: dict[str, Any]) -> str | None:
    if action_id == 'audio.set_volume':
        return f"Set volume to {params['percent']}%"
    if action_id == 'display.set_brightness':
        return f"Set brightness to {params['percent']}%"
    if action_id == 'audio.toggle_mute':
        return 'Mute system volume' if params['muted'] else 'Unmute system volume'
    if action_id == 'app.open_known':
        return f"Open {KNOWN_APPS[params['app']]['label']}"
    if action_id == 'media.open_platform_search':
        return f"Play on {_media_platform_label(params['platform'])}"
    return None


def _render_summary(action_id: str, params: dict[str, Any]) -> str | None:
    if action_id == 'audio.set_volume':
        return f"Set the Windows master volume to {params['percent']}%."
    if action_id == 'display.set_brightness':
        return f"Set display brightness to {params['percent']}% on supported devices."
    if action_id == 'audio.toggle_mute':
        return 'Mute the Windows master volume.' if params['muted'] else 'Unmute the Windows master volume.'
    if action_id == 'app.open_known':
        return f"Open {KNOWN_APPS[params['app']]['label']} on this PC."
    if action_id == 'media.open_platform_search':
        return f"Open {_media_platform_label(params['platform'])} for {params['query']}."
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


def _quote_arg(arg: str) -> str:
    if ' ' in arg or '"' in arg:
        return '"' + arg.replace('"', '\\"') + '"'
    return arg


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

    if action_id == 'audio.set_volume':
        return public, {'kind': 'python', 'callable': 'set_volume', 'percent': public['params']['percent']}
    if action_id == 'audio.toggle_mute':
        return public, {'kind': 'python', 'callable': 'set_mute', 'muted': public['params']['muted']}
    if action_id == 'display.set_brightness':
        return public, {'kind': 'powershell', 'script': _brightness_script(public['params']['percent'])}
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


