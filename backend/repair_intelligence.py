from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

try:
    import winreg
except ImportError:  # pragma: no cover - Windows-only feature
    winreg = None

from actions import public_action
from download_automation import _launch_and_observe, _stop_processes_for_executable
from runtime_paths import runtime_data_dir
from system_probe import probe_runtime_versions

EVENT_LIMIT = 8
SNAPSHOT_ROOT = runtime_data_dir() / "repair-snapshots"
UNINSTALL_CACHE_TTL_SECONDS = 30.0
_UNINSTALL_CACHE: dict[str, Any] = {"captured_at": 0.0, "items": []}

DLL_NAME_PATTERN = re.compile(r"\b([A-Za-z0-9_.-]+\.dll)\b", re.IGNORECASE)
WORD_PATTERN = re.compile(r"\b[a-z0-9][a-z0-9_.-]{2,}\b", re.IGNORECASE)
VC_PATTERNS = (
    "vcruntime",
    "msvcp",
    "concrt",
    "ucrtbase",
    "api-ms-win-crt",
    "visual c++",
    "vc++",
)
DIRECTX_PREFIXES = (
    "d3dx",
    "xinput",
    "x3daudio",
    "xaudio",
    "xapofx",
    "d3dcompiler",
    "dsetup",
    "dplayx",
    "ddraw",
    "dsound",
)
OPENAL_PATTERNS = ("openal32", "open al")
PHYSX_PATTERNS = ("physx", "physxloader")
MILES_PATTERNS = ("mss32", "miles sound", "_ail_", "ail_set_stream_volume", "myriad island")
DOTNET_PATTERNS = ("hostfxr", ".net", "dotnet", "coreclr", "clr.dll")
JAVA_PATTERNS = ("java", "javaw", "jdk", "jre", "jvm.dll")
PYTHON_PATTERNS = ("python", "pip", "python3")
NODE_PATTERNS = ("node", "npm", "node.exe")
IGNORE_TERMS = {
    "error",
    "system",
    "issue",
    "cannot",
    "could",
    "would",
    "with",
    "because",
    "after",
    "before",
    "dynamic",
    "library",
    "located",
    "proceed",
    "this",
    "that",
    "from",
    "into",
    "your",
    "window",
    "title",
    "working",
    "process",
    "memory",
    "source",
    "path",
}
DEFAULT_REGISTRY_EXPORTS = [
    r"HKCU\Environment",
    r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run",
    r"HKLM\Software\Microsoft\Windows\CurrentVersion\Run",
]
VENDOR_LINKS = {
    "intel": [
        {"label": "Intel Driver & Support Assistant", "url": "https://www.intel.com/content/www/us/en/support/detect.html", "kind": "official"},
        {"label": "Intel Download Center", "url": "https://www.intel.com/content/www/us/en/download-center/home.html", "kind": "official"},
    ],
    "nvidia": [
        {"label": "NVIDIA Drivers", "url": "https://www.nvidia.com/en-us/drivers/", "kind": "official"},
        {"label": "NVIDIA Manual Driver Search", "url": "https://www.nvidia.com/Download/index.aspx", "kind": "official"},
    ],
    "amd": [
        {"label": "AMD Drivers & Support", "url": "https://www.amd.com/en/support", "kind": "official"},
        {"label": "AMD Driver Downloads", "url": "https://www.amd.com/en/support/download/drivers.html", "kind": "official"},
    ],
    "realtek": [
        {"label": "Realtek Downloads", "url": "https://www.realtek.com/en/downloads", "kind": "official"},
    ],
    "microsoft": [
        {"label": "Windows Update", "url": "ms-settings:windowsupdate", "kind": "system"},
    ],
}


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _safe_slug(value: str, fallback: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "").strip()).strip("-._")
    return cleaned[:80] or fallback


def _normalize_snapshot_label(label: str, exe_file: Path | None = None) -> str:
    raw = str(label or "").strip()
    lowered = raw.lower()
    placeholder_like = (
        not raw
        or "paste the error text here" in lowered
        or "short note for the screenshot" in lowered
        or "selected exe" in lowered
        or raw.endswith("...")
    )
    if placeholder_like:
        if exe_file:
            return f"{exe_file.stem} repair snapshot"
        return "Scoped repair snapshot"
    return raw[:120]


def _normalize_text(*parts: str) -> str:
    return "\n".join(str(part or "").strip() for part in parts if str(part or "").strip())


def _run_powershell_json(script: str, timeout: float = 25.0) -> Any:
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    output = (result.stdout or result.stderr or "").strip()
    if not output:
        return {}
    try:
        return json.loads(output)
    except json.JSONDecodeError:
        return {"raw": output, "returncode": result.returncode}


def _truncate(value: str, limit: int = 320) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[: limit - 1].rstrip()}…"


def _extract_issue_terms(issue_text: str = "", issue_explanation: str = "", exe_path: str = "") -> list[str]:
    seen: set[str] = set()
    terms: list[str] = []
    blob = _normalize_text(issue_text, issue_explanation, Path(exe_path).name)

    for dll_name in DLL_NAME_PATTERN.findall(blob):
        lowered = dll_name.lower()
        if lowered not in seen:
            seen.add(lowered)
            terms.append(lowered)
        stem = Path(lowered).stem
        if stem not in seen:
            seen.add(stem)
            terms.append(stem)

    exe_name = Path(str(exe_path or "")).name.strip().lower()
    if exe_name.endswith(".exe"):
        stem = Path(exe_name).stem
        for item in (exe_name, stem):
            if item and item not in seen:
                seen.add(item)
                terms.append(item)

    for token in WORD_PATTERN.findall(blob.lower()):
        if token in IGNORE_TERMS or token in seen:
            continue
        if token.endswith(".exe") or token.endswith(".dll"):
            continue
        if len(token) < 4:
            continue
        seen.add(token)
        terms.append(token)

    return terms[:18]


def _entry_score(text: str, terms: list[str]) -> int:
    haystack = str(text or "").lower()
    score = 0
    for term in terms:
        if term and term in haystack:
            score += 3 if "." in term else 1
    return score


def _rank_entries(entries: list[dict[str, Any]], terms: list[str], limit: int = EVENT_LIMIT) -> list[dict[str, Any]]:
    if not entries:
        return []
    ranked = []
    for entry in entries:
        combined = " ".join(
            str(entry.get(key) or "")
            for key in ("title", "message", "provider", "product", "log_name", "device_name", "hardware_id")
        )
        ranked.append((entry, _entry_score(combined, terms)))
    ranked.sort(key=lambda item: (item[1], str(item[0].get("timestamp") or item[0].get("installed_on") or "")), reverse=True)
    if any(score > 0 for _, score in ranked):
        return [entry for entry, score in ranked if score > 0][:limit]
    return [entry for entry, _score in ranked[:limit]]


def _bool_status(value: bool | None) -> str:
    if value is True:
        return "present"
    if value is False:
        return "missing"
    return "unknown"


def _build_web_action(label: str, url: str, summary: str) -> dict[str, Any] | None:
    if not url:
        return None
    return public_action(
        "web.open_url",
        {
            "label": label,
            "url": url,
            "summary": summary,
        },
    )


def _load_uninstall_entries() -> list[dict[str, str]]:
    captured_at = float(_UNINSTALL_CACHE.get("captured_at") or 0.0)
    if _UNINSTALL_CACHE.get("items") and (time.monotonic() - captured_at) < UNINSTALL_CACHE_TTL_SECONDS:
        return list(_UNINSTALL_CACHE["items"])

    if winreg is None:
        return []

    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", 0),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0),
    ]
    entries: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for hive, root_path, access in roots:
        try:
            root_key = winreg.OpenKey(hive, root_path, 0, winreg.KEY_READ | access)
        except OSError:
            continue

        index = 0
        while True:
            try:
                subkey_name = winreg.EnumKey(root_key, index)
            except OSError:
                break
            index += 1

            try:
                subkey = winreg.OpenKey(root_key, subkey_name, 0, winreg.KEY_READ | access)
            except OSError:
                continue

            try:
                display_name = str(winreg.QueryValueEx(subkey, "DisplayName")[0]).strip()
            except OSError:
                continue
            if not display_name:
                continue

            version = ""
            publisher = ""
            install_date = ""
            try:
                version = str(winreg.QueryValueEx(subkey, "DisplayVersion")[0]).strip()
            except OSError:
                pass
            try:
                publisher = str(winreg.QueryValueEx(subkey, "Publisher")[0]).strip()
            except OSError:
                pass
            try:
                install_date = str(winreg.QueryValueEx(subkey, "InstallDate")[0]).strip()
            except OSError:
                pass

            dedupe_key = (display_name.lower(), version.lower())
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            entries.append(
                {
                    "display_name": display_name,
                    "version": version,
                    "publisher": publisher,
                    "install_date": install_date,
                }
            )

    _UNINSTALL_CACHE["captured_at"] = time.monotonic()
    _UNINSTALL_CACHE["items"] = list(entries)
    return entries


def _find_uninstall_match(*needles: str) -> dict[str, str] | None:
    lowered_needles = [str(needle or "").strip().lower() for needle in needles if str(needle or "").strip()]
    if not lowered_needles:
        return None
    for entry in _load_uninstall_entries():
        haystack = " ".join(
            (
                entry.get("display_name", ""),
                entry.get("version", ""),
                entry.get("publisher", ""),
            )
        ).lower()
        if any(needle in haystack for needle in lowered_needles):
            return entry
    return None


def _file_exists_in_windows(*relative_paths: str) -> bool:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    for relative in relative_paths:
        if (windir / relative).exists():
            return True
    return False


def _dotnet_installed() -> bool | None:
    try:
        result = subprocess.run(
            ["dotnet", "--list-runtimes"],
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        return False
    output = (result.stdout or result.stderr or "").strip()
    if not output:
        return False
    return True


def _runtime_map() -> dict[str, dict[str, str]]:
    return {str(item.get("key") or "").strip().lower(): item for item in probe_runtime_versions()}


def _resource_links(*links: dict[str, str]) -> list[dict[str, str]]:
    deduped: list[dict[str, str]] = []
    seen: set[str] = set()
    for link in links:
        url = str(link.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        deduped.append(
            {
                "label": str(link.get("label") or "Open link").strip(),
                "url": url,
                "kind": str(link.get("kind") or "reference").strip(),
            }
        )
    return deduped


def _dependency_item(
    *,
    key: str,
    label: str,
    confidence: int,
    status: str,
    reason: str,
    notes: list[str] | None = None,
    action: dict[str, Any] | None = None,
    links: list[dict[str, str]] | None = None,
    installed_detail: str = "",
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "confidence": max(1, min(99, int(confidence))),
        "status": status,
        "reason": reason,
        "notes": list(notes or []),
        "action": action,
        "links": list(links or []),
        "installed_detail": installed_detail,
    }


def collect_repair_intelligence(
    *,
    issue_text: str = "",
    issue_explanation: str = "",
    exe_path: str = "",
    hours: int = 24,
    limit: int = EVENT_LIMIT,
) -> dict[str, Any]:
    hours = max(1, min(168, int(hours or 24)))
    terms = _extract_issue_terms(issue_text, issue_explanation, exe_path)
    script = rf"""
$ErrorActionPreference = 'SilentlyContinue'
$start = (Get-Date).AddHours(-{hours})
$events = @()
foreach ($logName in @('Application', 'System')) {{
  $events += Get-WinEvent -FilterHashtable @{{ LogName = $logName; StartTime = $start }} -MaxEvents 80 -ErrorAction SilentlyContinue |
    Where-Object {{ $_.LevelDisplayName -in @('Error', 'Warning') }} |
    Select-Object -First 40
}}
$eventPayload = $events |
  Sort-Object TimeCreated -Descending |
  Select-Object -First 40 |
  ForEach-Object {{
    [PSCustomObject]@{{
      timestamp = if ($_.TimeCreated) {{ $_.TimeCreated.ToString('o') }} else {{ '' }}
      log_name = [string]$_.LogName
      provider = [string]$_.ProviderName
      level = [string]$_.LevelDisplayName
      event_id = [int]$_.Id
      message = [string]$_.Message
    }}
  }}
$reliabilityPayload = Get-CimInstance Win32_ReliabilityRecords -ErrorAction SilentlyContinue |
  Sort-Object TimeGenerated -Descending |
  Select-Object -First 30 |
  ForEach-Object {{
    [PSCustomObject]@{{
      timestamp = try {{ ([datetime]$_.TimeGenerated).ToString('o') }} catch {{ [string]$_.TimeGenerated }}
      source = [string]$_.SourceName
      product = [string]$_.ProductName
      event_identifier = [string]$_.EventIdentifier
      message = [string]$_.Message
    }}
  }}
$hotfixPayload = Get-HotFix -ErrorAction SilentlyContinue |
  Sort-Object InstalledOn -Descending |
  Select-Object -First 8 |
  ForEach-Object {{
    [PSCustomObject]@{{
      installed_on = if ($_.InstalledOn) {{ try {{ ([datetime]$_.InstalledOn).ToString('o') }} catch {{ [string]$_.InstalledOn }} }} else {{ '' }}
      title = [string]$_.HotFixID
      description = [string]$_.Description
      installed_by = [string]$_.InstalledBy
    }}
  }}
$msiPayload = Get-WinEvent -FilterHashtable @{{ LogName = 'Application'; StartTime = $start; ProviderName = 'MsiInstaller' }} -MaxEvents 20 -ErrorAction SilentlyContinue |
  Sort-Object TimeCreated -Descending |
  Select-Object -First 8 |
  ForEach-Object {{
    [PSCustomObject]@{{
      installed_on = if ($_.TimeCreated) {{ $_.TimeCreated.ToString('o') }} else {{ '' }}
      title = 'MsiInstaller'
      description = [string]$_.Id
      installed_by = [string]$_.Message
    }}
  }}
[PSCustomObject]@{{
  events = $eventPayload
  reliability = $reliabilityPayload
  hotfixes = $hotfixPayload
  installs = $msiPayload
}} | ConvertTo-Json -Depth 6 -Compress
"""
    payload = _run_powershell_json(script, timeout=28.0)

    raw_events = payload.get("events") or []
    events = [
        {
            "timestamp": str(item.get("timestamp") or ""),
            "log_name": str(item.get("log_name") or ""),
            "provider": str(item.get("provider") or ""),
            "level": str(item.get("level") or ""),
            "event_id": int(item.get("event_id") or 0),
            "message": _truncate(item.get("message") or ""),
        }
        for item in raw_events
    ]
    raw_reliability = payload.get("reliability") or []
    reliability = [
        {
            "timestamp": str(item.get("timestamp") or ""),
            "provider": str(item.get("source") or ""),
            "product": str(item.get("product") or ""),
            "event_id": str(item.get("event_identifier") or ""),
            "message": _truncate(item.get("message") or ""),
        }
        for item in raw_reliability
    ]

    hotfixes = [
        {
            "kind": "update",
            "installed_on": str(item.get("installed_on") or ""),
            "title": str(item.get("title") or ""),
            "description": str(item.get("description") or ""),
            "detail": _truncate(item.get("installed_by") or ""),
        }
        for item in (payload.get("hotfixes") or [])
    ]
    installs = [
        {
            "kind": "installer",
            "installed_on": str(item.get("installed_on") or ""),
            "title": str(item.get("title") or ""),
            "description": str(item.get("description") or ""),
            "detail": _truncate(item.get("installed_by") or ""),
        }
        for item in (payload.get("installs") or [])
    ]

    ranked_events = _rank_entries(events, terms, limit=limit)
    ranked_reliability = _rank_entries(reliability, terms, limit=limit)
    recent_changes = sorted(hotfixes + installs, key=lambda item: str(item.get("installed_on") or ""), reverse=True)[:limit]

    related_count = len(ranked_events) + len(ranked_reliability)
    if related_count:
        summary = (
            f"Found {len(ranked_events)} matching Event Viewer signal"
            f"{'' if len(ranked_events) == 1 else 's'} and {len(ranked_reliability)} Reliability Monitor item"
            f"{'' if len(ranked_reliability) == 1 else 's'} from the last {hours} hour"
            f"{'' if hours == 1 else 's'}."
        )
    else:
        summary = (
            f"No strong issue-specific system signal matched the current text in the last {hours} hour"
            f"{'' if hours == 1 else 's'}, so this view is showing the newest general health entries instead."
        )

    return {
        "summary": summary,
        "hours": hours,
        "matched_terms": terms,
        "event_viewer": ranked_events,
        "reliability": ranked_reliability,
        "recent_changes": recent_changes,
    }


def diagnose_dependencies(
    *,
    issue_text: str = "",
    issue_explanation: str = "",
    exe_path: str = "",
) -> dict[str, Any]:
    normalized = _normalize_text(issue_text, issue_explanation).lower()
    runtime_map = _runtime_map()
    matches: list[dict[str, Any]] = []

    def add_item(item: dict[str, Any]) -> None:
        if any(existing["key"] == item["key"] for existing in matches):
            return
        matches.append(item)

    if any(pattern in normalized for pattern in VC_PATTERNS):
        vc_match = _find_uninstall_match("visual c++", "redistributable")
        vc_links = _resource_links(
            {"label": "Microsoft VC++ x64 (latest supported)", "url": "https://aka.ms/vc14/vc_redist.x64.exe", "kind": "official"},
            {"label": "Microsoft VC++ x86 (latest supported)", "url": "https://aka.ms/vc14/vc_redist.x86.exe", "kind": "official"},
            {"label": "Microsoft Learn: latest supported VC++ redistributables", "url": "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist", "kind": "official"},
        )
        add_item(
            _dependency_item(
                key="vcpp",
                label="Microsoft Visual C++ Redistributable",
                confidence=96,
                status=_bool_status(vc_match is not None),
                reason="The issue text references VC++ runtime DLLs or Universal CRT components that usually come from the Microsoft redistributables.",
                notes=[
                    "Install both x64 and x86 when the app or game family is unclear.",
                    "A present redistributable can still be the wrong year or architecture, so repair installs are still valid.",
                ],
                action=_build_web_action(
                    "Open Microsoft VC++ download",
                    vc_links[0]["url"],
                    "Open the official Microsoft VC++ x64 redistributable download.",
                ),
                links=vc_links,
                installed_detail=(f"Detected: {vc_match['display_name']} {vc_match['version']}".strip() if vc_match else ""),
            )
        )

    if any(pattern in normalized for pattern in DIRECTX_PREFIXES) or any(pattern in normalized for pattern in MILES_PATTERNS):
        directx_present = _file_exists_in_windows(r"System32\d3dx9_43.dll", r"SysWOW64\d3dx9_43.dll")
        directx_links = _resource_links(
            {"label": "Microsoft DirectX End-User Runtime Web Installer", "url": "https://www.microsoft.com/en-us/download/details.aspx?id=35&lc=1033", "kind": "official"},
            {"label": "Microsoft DirectX End-User Runtimes (June 2010)", "url": "https://www.microsoft.com/en-us/download/details.aspx?id=8109", "kind": "official"},
        )
        add_item(
            _dependency_item(
                key="directx_legacy",
                label="Legacy DirectX runtime",
                confidence=92 if any(pattern in normalized for pattern in DIRECTX_PREFIXES) else 84,
                status=_bool_status(directx_present),
                reason="Older games often depend on the optional DirectX runtime files that are not included with a clean Windows install by default.",
                notes=[
                    "This is especially common when the DLL name starts with d3dx, xinput, xaudio, or when the game uses older middleware such as Miles.",
                ],
                action=_build_web_action(
                    "Open DirectX runtime download",
                    directx_links[0]["url"],
                    "Open the official Microsoft DirectX runtime installer.",
                ),
                links=directx_links,
                installed_detail="Legacy DirectX helper DLLs were detected in Windows." if directx_present else "",
            )
        )

    if any(pattern in normalized for pattern in MILES_PATTERNS):
        miles_links = _resource_links(
            {"label": "Microsoft DirectX End-User Runtime Web Installer", "url": "https://www.microsoft.com/en-us/download/details.aspx?id=35&lc=1033", "kind": "official"},
            {"label": "DLL-files page for mss32.dll", "url": "https://www.dll-files.com/mss32.dll.html", "kind": "manual"},
        )
        add_item(
            _dependency_item(
                key="miles_audio_bundle",
                label="Miles Sound System app bundle",
                confidence=97,
                status="bundle-specific",
                reason="mss32.dll belongs to the Miles Sound System stack and is usually bundled with the exact game or mod build instead of installed system-wide.",
                notes=[
                    "If one mss32.dll build works and another triggers an entry-point error, this is almost always a version mismatch, not a microphone/privacy problem.",
                    "Keep the matching DLL beside the game EXE rather than copying it into System32.",
                ],
                action=None,
                links=miles_links,
            )
        )

    if any(pattern in normalized for pattern in OPENAL_PATTERNS):
        openal_match = _find_uninstall_match("openal")
        add_item(
            _dependency_item(
                key="openal",
                label="OpenAL runtime",
                confidence=88,
                status=_bool_status(openal_match is not None or _file_exists_in_windows(r"System32\OpenAL32.dll", r"SysWOW64\OpenAL32.dll")),
                reason="The issue text points to the OpenAL audio runtime, which some games still install separately.",
                notes=["Creative and OpenAL installers are usually used when the game package does not ship the DLL beside the EXE."],
                action=_build_web_action(
                    "Open OpenAL downloads",
                    "https://www.openal.org/downloads/",
                    "Open the OpenAL download page.",
                ),
                links=_resource_links({"label": "OpenAL downloads", "url": "https://www.openal.org/downloads/", "kind": "official"}),
                installed_detail=(f"Detected: {openal_match['display_name']} {openal_match['version']}".strip() if openal_match else ""),
            )
        )

    if any(pattern in normalized for pattern in PHYSX_PATTERNS):
        physx_match = _find_uninstall_match("physx")
        add_item(
            _dependency_item(
                key="physx",
                label="NVIDIA PhysX runtime",
                confidence=86,
                status=_bool_status(physx_match is not None),
                reason="The text mentions PhysX, which usually means the app expects the standalone NVIDIA runtime or a compatible game package.",
                notes=["A present PhysX install can still be outdated for the specific game build, so reinstalling it can be valid."],
                action=_build_web_action(
                    "Open NVIDIA driver downloads",
                    "https://www.nvidia.com/en-us/drivers/",
                    "Open NVIDIA's official driver and PhysX download page.",
                ),
                links=_resource_links({"label": "NVIDIA Drivers", "url": "https://www.nvidia.com/en-us/drivers/", "kind": "official"}),
                installed_detail=(f"Detected: {physx_match['display_name']} {physx_match['version']}".strip() if physx_match else ""),
            )
        )

    if any(pattern in normalized for pattern in DOTNET_PATTERNS):
        dotnet_present = _dotnet_installed()
        add_item(
            _dependency_item(
                key="dotnet",
                label=".NET runtime",
                confidence=85,
                status=_bool_status(dotnet_present),
                reason="The error signature points at a .NET or hostfxr-style runtime dependency.",
                notes=["Desktop apps may require either the .NET Desktop Runtime or ASP.NET/Core runtime depending on how they were packaged."],
                action=_build_web_action(
                    "Open .NET downloads",
                    "https://dotnet.microsoft.com/en-us/download/dotnet",
                    "Open the official .NET downloads page.",
                ),
                links=_resource_links({"label": ".NET downloads", "url": "https://dotnet.microsoft.com/en-us/download/dotnet", "kind": "official"}),
            )
        )

    if any(pattern in normalized for pattern in JAVA_PATTERNS):
        java_runtime = runtime_map.get("java", {})
        java_missing = str(java_runtime.get("status") or "").lower() != "ok"
        add_item(
            _dependency_item(
                key="java",
                label="Java runtime / JDK",
                confidence=80,
                status=_bool_status(not java_missing),
                reason="The error text looks Java-related, so the installed JRE/JDK and PATH state are worth checking.",
                notes=["This project can already install or update Java from the System page."],
                action=public_action("runtime.install_package", {"runtime": "java"}),
                links=[],
                installed_detail=str(java_runtime.get("version") or ""),
            )
        )

    if any(pattern in normalized for pattern in PYTHON_PATTERNS):
        python_runtime = runtime_map.get("python", {})
        add_item(
            _dependency_item(
                key="python",
                label="Python runtime",
                confidence=76,
                status=_bool_status(str(python_runtime.get("status") or "").lower() == "ok"),
                reason="The text points at Python runtime files or a missing Python command on PATH.",
                notes=["If multiple Python versions are installed, PATH order can matter more than the raw install count."],
                action=public_action("runtime.install_package", {"runtime": "python"}),
                links=[],
                installed_detail=str(python_runtime.get("version") or ""),
            )
        )

    if any(pattern in normalized for pattern in NODE_PATTERNS):
        node_runtime = runtime_map.get("nodejs", {})
        add_item(
            _dependency_item(
                key="nodejs",
                label="Node.js runtime",
                confidence=72,
                status=_bool_status(str(node_runtime.get("status") or "").lower() == "ok"),
                reason="The message looks like a Node.js or npm runtime problem, so the installed runtime and PATH are worth checking first.",
                notes=["Node side-by-side installs can be valid, but the shell must see the intended version first on PATH."],
                action=public_action("runtime.install_package", {"runtime": "nodejs"}),
                links=[],
                installed_detail=str(node_runtime.get("version") or ""),
            )
        )

    if not matches:
        return {
            "summary": "No strong prerequisite signature was detected from the current issue text yet, so the dependency doctor does not have a confident runtime recommendation for this case.",
            "matches": [],
        }

    summary = "Top prerequisite checks: " + ", ".join(
        f"{item['label']} ({item['status']})" for item in matches[:4]
    )
    return {
        "summary": summary,
        "matches": matches,
    }


def _infer_vendor(device_name: str, manufacturer: str, hardware_id: str) -> str:
    text = " ".join((device_name, manufacturer, hardware_id)).lower()
    if "ven_8086" in text or "vid_8086" in text or "intel" in text:
        return "intel"
    if "ven_10de" in text or "vid_10de" in text or "nvidia" in text or "geforce" in text:
        return "nvidia"
    if "ven_1002" in text or "ven_1022" in text or "vid_1002" in text or "amd" in text or "radeon" in text:
        return "amd"
    if "ven_10ec" in text or "vid_10ec" in text or "realtek" in text:
        return "realtek"
    if "microsoft" in text:
        return "microsoft"
    return ""


def resolve_driver_health(*, limit: int = 8) -> dict[str, Any]:
    limit = max(1, min(20, int(limit or 8)))
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$devices = Get-CimInstance Win32_PnPEntity -ErrorAction SilentlyContinue |
  Where-Object { $_.Name } |
  ForEach-Object {
    [PSCustomObject]@{
      device_name = [string]$_.Name
      manufacturer = [string]$_.Manufacturer
      pnp_class = [string]$_.PNPClass
      hardware_id = [string]$_.PNPDeviceID
      service = [string]$_.Service
      status = [string]$_.Status
      error_code = [int]$_.ConfigManagerErrorCode
      present = if ($_.Present -eq $null) { $true } else { [bool]$_.Present }
    }
  }
$devices | ConvertTo-Json -Depth 4 -Compress
"""
    payload = _run_powershell_json(script, timeout=20.0)
    if isinstance(payload, dict) and "device_name" in payload:
        raw_devices = [payload]
    elif isinstance(payload, list):
        raw_devices = list(payload or [])
    else:
        raw_devices = []

    devices: list[dict[str, Any]] = []
    for item in raw_devices:
        if not isinstance(item, dict):
            continue
        device_name = str(item.get("device_name") or "").strip()
        if not device_name:
            continue
        manufacturer = str(item.get("manufacturer") or "").strip()
        pnp_class = str(item.get("pnp_class") or "").strip()
        hardware_id = str(item.get("hardware_id") or "").strip()
        status = str(item.get("status") or "").strip() or "Unknown"
        error_code = int(item.get("error_code") or 0)
        vendor = _infer_vendor(device_name, manufacturer, hardware_id)
        problem = error_code != 0 or status.lower() not in {"ok", "degraded"}
        class_priority = 0 if pnp_class.lower() in {"display", "media", "net", "bluetooth"} else 1
        devices.append(
            {
                "device_name": device_name,
                "manufacturer": manufacturer,
                "pnp_class": pnp_class,
                "hardware_id": hardware_id,
                "service": str(item.get("service") or "").strip(),
                "status": status,
                "error_code": error_code,
                "problem": problem,
                "vendor": vendor,
                "resources": VENDOR_LINKS.get(vendor, []),
                "_sort": (0 if problem else 1, class_priority, device_name.lower()),
            }
        )

    devices.sort(key=lambda item: item["_sort"])
    selected = [{k: v for k, v in item.items() if not k.startswith("_")} for item in devices[:limit]]
    problem_count = sum(1 for item in selected if item.get("problem"))
    summary = (
        f"{problem_count} device{'s' if problem_count != 1 else ''} need attention."
        if problem_count
        else "No immediate driver fault stood out in the top hardware scan, but official vendor pages are ready for the main device families."
    )
    quick_actions = [
        public_action("config.open_device_manager"),
        public_action("config.open_windows_update"),
        public_action("driver.start_windows_update_scan"),
    ]
    return {
        "summary": summary,
        "devices": selected,
        "quick_actions": [action for action in quick_actions if action],
    }


def _dll_targets_from_issue(exe_path: Path, issue_text: str, issue_explanation: str) -> list[Path]:
    targets: list[Path] = []
    seen: set[str] = set()
    for dll_name in DLL_NAME_PATTERN.findall(_normalize_text(issue_text, issue_explanation)):
        sibling = exe_path.parent / dll_name
        key = str(sibling).lower()
        if key in seen:
            continue
        seen.add(key)
        targets.append(sibling)
    return targets


def _export_registry_key(key_path: str, destination: Path) -> dict[str, Any]:
    result = subprocess.run(
        ["reg", "export", key_path, str(destination), "/y"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    message = (result.stdout or result.stderr or "").strip()
    return {
        "key_path": key_path,
        "path": str(destination),
        "status": "completed" if result.returncode == 0 else "skipped",
        "message": message,
    }


def _import_registry_key(path: Path) -> dict[str, Any]:
    result = subprocess.run(
        ["reg", "import", str(path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    message = (result.stdout or result.stderr or "").strip()
    return {
        "path": str(path),
        "status": "completed" if result.returncode == 0 else "failed",
        "message": message,
    }


def _attempt_restore_point(description: str) -> dict[str, Any]:
    script = rf"""
$ErrorActionPreference = 'Stop'
try {{
  Checkpoint-Computer -Description '{description.replace("'", "''")}' -RestorePointType 'MODIFY_SETTINGS' | Out-Null
  [PSCustomObject]@{{ status = 'created'; message = 'Windows accepted the restore point request.' }}
}} catch {{
  [PSCustomObject]@{{ status = 'skipped'; message = [string]$_.Exception.Message }}
}} | ConvertTo-Json -Compress
"""
    payload = _run_powershell_json(script, timeout=40.0)
    return {
        "status": str(payload.get("status") or "skipped"),
        "message": str(payload.get("message") or ""),
    }


def create_repair_snapshot(
    *,
    label: str = "",
    issue_text: str = "",
    issue_explanation: str = "",
    exe_path: str = "",
    registry_paths: list[str] | None = None,
    extra_paths: list[str] | None = None,
) -> dict[str, Any]:
    exe_file = Path(str(exe_path or "")).expanduser() if exe_path else None
    if exe_file and not exe_file.exists():
        raise FileNotFoundError("The target executable path does not exist.")

    normalized_label = _normalize_snapshot_label(label, exe_file)
    SNAPSHOT_ROOT.mkdir(parents=True, exist_ok=True)
    snapshot_id = f"{int(time.time() * 1000)}-{os.getpid()}-{_safe_slug(normalized_label or (exe_file.stem if exe_file else 'snapshot'), 'snapshot')}"
    snapshot_dir = SNAPSHOT_ROOT / snapshot_id
    files_dir = snapshot_dir / "files"
    registry_dir = snapshot_dir / "registry"
    files_dir.mkdir(parents=True, exist_ok=True)
    registry_dir.mkdir(parents=True, exist_ok=True)

    file_targets: list[Path] = []
    if exe_file:
        file_targets.append(exe_file)
        file_targets.extend(_dll_targets_from_issue(exe_file, issue_text, issue_explanation))
    for raw_path in extra_paths or []:
        candidate = Path(str(raw_path or "")).expanduser()
        if candidate and str(candidate) not in {str(path) for path in file_targets}:
            file_targets.append(candidate)

    file_entries: list[dict[str, Any]] = []
    for index, target in enumerate(file_targets, start=1):
        resolved = Path(target)
        existed = resolved.exists()
        snapshot_copy = files_dir / f"{index:02d}-{resolved.name}"
        if existed:
            shutil.copy2(resolved, snapshot_copy)
        file_entries.append(
            {
                "original_path": str(resolved),
                "snapshot_path": str(snapshot_copy) if existed else "",
                "original_exists": existed,
                "size": resolved.stat().st_size if existed else 0,
            }
        )

    registry_entries: list[dict[str, Any]] = []
    merged_registry_paths = []
    seen_registry: set[str] = set()
    for path in [*(registry_paths or []), *DEFAULT_REGISTRY_EXPORTS]:
        normalized = str(path or "").strip()
        if not normalized or normalized.lower() in seen_registry:
            continue
        seen_registry.add(normalized.lower())
        merged_registry_paths.append(normalized)

    for index, key_path in enumerate(merged_registry_paths, start=1):
        destination = registry_dir / f"{index:02d}-{_safe_slug(key_path, 'registry')}.reg"
        registry_entries.append(_export_registry_key(key_path, destination))

    env_snapshot = {
        "captured_at": _now_iso(),
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
        "JAVA_HOME": os.environ.get("JAVA_HOME", ""),
        "NODE_ENV": os.environ.get("NODE_ENV", ""),
    }
    (snapshot_dir / "environment.json").write_text(json.dumps(env_snapshot, indent=2), encoding="utf-8")

    restore_point = _attempt_restore_point(f"CTRL+YOU {snapshot_id[:48]}")
    manifest = {
        "snapshot_id": snapshot_id,
        "created_at": _now_iso(),
        "label": normalized_label,
        "exe_path": str(exe_file) if exe_file else "",
        "issue_text": issue_text,
        "issue_explanation": issue_explanation,
        "restore_point": restore_point,
        "files": file_entries,
        "registry_exports": registry_entries,
    }
    (snapshot_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        **manifest,
        "snapshot_path": str(snapshot_dir),
        "summary": (
            f"Created a scoped rollback snapshot with {sum(1 for item in file_entries if item['original_exists'])} file backup"
            f"{'' if sum(1 for item in file_entries if item['original_exists']) == 1 else 's'} and {sum(1 for item in registry_entries if item['status'] == 'completed')} registry export"
            f"{'' if sum(1 for item in registry_entries if item['status'] == 'completed') == 1 else 's'}."
        ),
    }


def restore_repair_snapshot(*, snapshot_id: str = "", snapshot_path: str = "") -> dict[str, Any]:
    resolved_path = Path(str(snapshot_path or "")).expanduser() if snapshot_path else SNAPSHOT_ROOT / str(snapshot_id or "").strip()
    manifest_path = resolved_path / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError("The requested repair snapshot could not be found.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    restored_files = 0
    removed_files = 0
    registry_results: list[dict[str, Any]] = []

    for file_entry in manifest.get("files", []):
        original_path_text = str(file_entry.get("original_path") or "").strip()
        if not original_path_text:
            continue
        original_path = Path(original_path_text)
        snapshot_copy = Path(str(file_entry.get("snapshot_path") or ""))
        if file_entry.get("original_exists") and snapshot_copy.exists():
            original_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snapshot_copy, original_path)
            restored_files += 1
        elif not file_entry.get("original_exists") and original_path.exists():
            original_path.unlink()
            removed_files += 1

    for reg_entry in manifest.get("registry_exports", []):
        if str(reg_entry.get("status") or "").lower() != "completed":
            continue
        reg_path = Path(str(reg_entry.get("path") or ""))
        if reg_path.exists():
            registry_results.append(_import_registry_key(reg_path))

    return {
        "snapshot_id": manifest.get("snapshot_id") or resolved_path.name,
        "snapshot_path": str(resolved_path),
        "restored_files": restored_files,
        "removed_files": removed_files,
        "registry_results": registry_results,
        "summary": (
            f"Rollback restored {restored_files} file backup"
            f"{'' if restored_files == 1 else 's'} and removed {removed_files} file"
            f"{'' if removed_files == 1 else 's'} that did not exist when the snapshot was taken."
        ),
    }


def verify_repair_outcome(
    *,
    exe_path: str,
    issue_text: str = "",
    issue_explanation: str = "",
) -> dict[str, Any]:
    exe_file = Path(str(exe_path or "")).expanduser()
    if not exe_file.exists():
        raise FileNotFoundError("The target executable path does not exist.")

    cleanup = _stop_processes_for_executable(exe_file)
    launch = _launch_and_observe(exe_file)
    message = str(launch.get("message") or "")
    if launch.get("admin_requested"):
        status = "manual_verification_required"
    elif launch.get("success"):
        status = "verified_fixed"
    elif "same family of error dialog" in message.lower():
        status = "same_error_detected"
    elif "exited with code" in message.lower():
        status = "launch_failed"
    else:
        status = "launch_changed"

    return {
        "status": status,
        "summary": message,
        "cleanup": cleanup,
        "launch": launch,
        "issue_text": issue_text,
        "issue_explanation": issue_explanation,
    }
