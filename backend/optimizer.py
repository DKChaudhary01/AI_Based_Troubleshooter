from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import shutil
import subprocess
import time
import winreg
from pathlib import Path
from typing import Any

from runtime_paths import runtime_data_dir

ALLOWED_TEMP_DIRECTORIES = (
    Path(os.environ.get("TEMP") or Path.home() / "AppData" / "Local" / "Temp"),
    Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Temp",
    Path(os.environ.get("WINDIR") or "C:\\Windows") / "Temp",
)
PROCESS_SCAN_LIMIT = 18
PROCESS_MEMORY_THRESHOLD = 120 * 1024 * 1024
TEMP_FILE_AGE_SECONDS = 60 * 60 * 6
TEMP_SCAN_FILE_LIMIT = 60000
PROTECTED_PROCESS_NAMES = {
    "applicationframehost",
    "audiodg",
    "conhost",
    "csrss",
    "ctrl+you",
    "ctrl-you-backend",
    "ctfmon",
    "dwm",
    "explorer",
    "fontdrvhost",
    "idle",
    "lsass",
    "node",
    "powershell",
    "python",
    "registry",
    "runtimebroker",
    "searchhost",
    "searchindexer",
    "secure system",
    "securityhealthservice",
    "shellexperiencehost",
    "smss",
    "startmenuexperiencehost",
    "system",
    "system idle process",
    "taskhostw",
    "textinputhost",
    "widgets",
    "wininit",
    "winlogon",
}
UNINSTALL_ROOTS: tuple[tuple[int, str, str, bool, int], ...] = (
    (winreg.HKEY_CURRENT_USER, "HKCU", r"Software\Microsoft\Windows\CurrentVersion\Uninstall", False, 0),
    (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", True, winreg.KEY_WOW64_64KEY),
    (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", True, winreg.KEY_WOW64_32KEY),
)
REGISTRY_CLEANUP_TEMPLATE = r"""
$ErrorActionPreference = 'Stop'
$backupRoot = '{backup_root}'
$items = @(
{items}
)

New-Item -ItemType Directory -Path $backupRoot -Force | Out-Null

foreach ($item in $items) {{
  $safeName = ($item.safe_name -replace '[^a-zA-Z0-9._-]', '_')
  $backupFile = Join-Path $backupRoot ($safeName + '.reg')
  & reg export $item.registry_path $backupFile /y | Out-Null
  Remove-Item -LiteralPath ("Registry::" + $item.registry_path) -Recurse -Force
}}

Write-Output ("Removed {count} stale uninstall entr" + $(if ({count} -eq 1) {{'y'}} else {{'ies'}}) + ". Backups were written to " + $backupRoot)
"""


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _bytes_to_human(value: int) -> str:
    size = float(max(value, 0))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


def _clamp_percent(value: float) -> int:
    return max(0, min(100, int(round(value))))


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _encode_powershell(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def _drive_type(path: str) -> int:
    try:
        return int(ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(path)))
    except Exception:
        return 0


def _scan_drives() -> list[dict[str, Any]]:
    drives: list[dict[str, Any]] = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        root = f"{letter}:\\"
        if not os.path.exists(root):
            continue
        drive_type = _drive_type(root)
        if drive_type not in {2, 3}:
            continue
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        free_percent = _clamp_percent((usage.free / usage.total) * 100 if usage.total else 0)
        drives.append(
            {
                "id": letter.lower(),
                "path": root,
                "label": f"{letter}: drive",
                "total_bytes": int(usage.total),
                "used_bytes": int(usage.used),
                "free_bytes": int(usage.free),
                "free_percent": free_percent,
                "total_human": _bytes_to_human(int(usage.total)),
                "used_human": _bytes_to_human(int(usage.used)),
                "free_human": _bytes_to_human(int(usage.free)),
            }
        )
    return drives


def _unique_existing_paths(paths: tuple[Path, ...]) -> list[Path]:
    unique: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        try:
            resolved = str(path.resolve()).lower()
        except OSError:
            resolved = str(path).lower()
        if resolved in seen or not path.exists():
            continue
        seen.add(resolved)
        unique.append(path)
    return unique


def _scan_directory_size(path: Path, *, older_than_seconds: int = TEMP_FILE_AGE_SECONDS) -> dict[str, Any]:
    total_bytes = 0
    file_count = 0
    deleted_candidate_count = 0
    cutoff = time.time() - older_than_seconds
    scanned = 0
    truncated = False

    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    scanned += 1
                    if scanned > TEMP_SCAN_FILE_LIMIT:
                        truncated = True
                        break
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                            continue
                        stat = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.st_mtime > cutoff:
                        continue
                    file_count += 1
                    total_bytes += int(stat.st_size)
                    deleted_candidate_count += 1
        except OSError:
            continue
        if truncated:
            break

    return {
        "path": str(path),
        "estimated_bytes": total_bytes,
        "estimated_human": _bytes_to_human(total_bytes),
        "file_count": file_count,
        "candidate_count": deleted_candidate_count,
        "truncated": truncated,
        "requires_admin": str(path).lower().startswith(str(Path(os.environ.get("WINDIR") or "C:\\Windows")).lower()),
    }


def _estimate_junk_files() -> dict[str, Any]:
    locations = [_scan_directory_size(path) for path in _unique_existing_paths(ALLOWED_TEMP_DIRECTORIES)]
    estimated_bytes = sum(item["estimated_bytes"] for item in locations)
    return {
        "estimated_bytes": estimated_bytes,
        "estimated_human": _bytes_to_human(estimated_bytes),
        "locations": locations,
        "requires_admin": any(item["requires_admin"] for item in locations),
    }


def _run_powershell_json(script: str) -> list[dict[str, Any]]:
    process = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=25,
        check=False,
    )
    if process.returncode != 0:
        return []
    text = (process.stdout or "").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return []
    if isinstance(parsed, dict):
        return [parsed]
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    return []


def _scan_idle_processes() -> list[dict[str, Any]]:
    protected = ",".join(f"'{name}'" for name in sorted(PROTECTED_PROCESS_NAMES))
    windir = (os.environ.get("WINDIR") or "C:\\Windows").replace("'", "''")
    script = f"""
$ErrorActionPreference = 'SilentlyContinue'
$protected = @({protected})
$items = Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 200
$results = @()
foreach ($proc in $items) {{
  if ($protected -contains $proc.ProcessName.ToLower()) {{ continue }}
  if ([int64]$proc.WorkingSet64 -lt {PROCESS_MEMORY_THRESHOLD}) {{ continue }}
  $hasWindow = $proc.MainWindowHandle -ne 0 -or -not [string]::IsNullOrWhiteSpace($proc.MainWindowTitle)
  if ($hasWindow) {{ continue }}
  $path = ''
  try {{ $path = [string]$proc.Path }} catch {{ $path = '' }}
  if ([string]::IsNullOrWhiteSpace($path)) {{ continue }}
  if ($path.StartsWith('{windir}', [System.StringComparison]::OrdinalIgnoreCase)) {{ continue }}
  $results += [PSCustomObject]@{{
    pid = [int]$proc.Id
    name = [string]$proc.ProcessName
    memory_bytes = [int64]$proc.WorkingSet64
    cpu_seconds = [double]($(if ($null -ne $proc.CPU) {{ $proc.CPU }} else {{ 0 }}))
    path = $path
  }}
}}
$results | Select-Object -First {PROCESS_SCAN_LIMIT} | ConvertTo-Json -Compress
"""
    items = _run_powershell_json(script)
    normalized: list[dict[str, Any]] = []
    for item in items[:PROCESS_SCAN_LIMIT]:
        pid = int(item.get("pid") or 0)
        name = str(item.get("name") or "").strip()
        if not pid or not name:
            continue
        memory_bytes = int(item.get("memory_bytes") or 0)
        normalized.append(
            {
                "id": str(pid),
                "pid": pid,
                "name": name,
                "memory_bytes": memory_bytes,
                "memory_human": _bytes_to_human(memory_bytes),
                "cpu_seconds": round(float(item.get("cpu_seconds") or 0), 1),
                "path": str(item.get("path") or ""),
                "risk": "medium",
            }
        )
    return normalized


def _read_reg_value(key: Any, name: str) -> Any:
    try:
        value, _ = winreg.QueryValueEx(key, name)
        return value
    except OSError:
        return None


def _extract_command_path(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    quoted = re.match(r'^"([^"]+)"', text)
    if quoted:
        return quoted.group(1)
    exe_match = re.match(r"^([A-Za-z]:\\[^\\/:*?\"<>|]+(?:\\[^\\/:*?\"<>|]+)*?\.exe)", text, flags=re.IGNORECASE)
    if exe_match:
        return exe_match.group(1)
    return text.split(" ")[0]


def _registry_entry_issue(uninstall_string: str, install_location: str, display_icon: str) -> str | None:
    uninstall_target = _extract_command_path(uninstall_string)
    icon_target = _extract_command_path(display_icon)
    if uninstall_target and not os.path.exists(uninstall_target):
        return "Recorded uninstaller path is missing."
    if install_location and not os.path.exists(install_location):
        return "Install location is missing."
    if not uninstall_string and install_location and not os.path.exists(install_location):
        return "Install location is missing and no uninstaller is recorded."
    if not uninstall_string and not install_location and icon_target and not os.path.exists(icon_target):
        return "Display icon target is missing and no uninstaller is recorded."
    return None


def _scan_stale_uninstall_entries() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for root, hive_name, subkey_path, requires_admin, view_flag in UNINSTALL_ROOTS:
        try:
            parent = winreg.OpenKey(root, subkey_path, 0, winreg.KEY_READ | view_flag)
        except OSError:
            continue
        with parent:
            subkey_count = winreg.QueryInfoKey(parent)[0]
            for index in range(subkey_count):
                try:
                    child_name = winreg.EnumKey(parent, index)
                except OSError:
                    continue
                child_path = f"{subkey_path}\\{child_name}"
                try:
                    child = winreg.OpenKey(root, child_path, 0, winreg.KEY_READ | view_flag)
                except OSError:
                    continue
                with child:
                    display_name = str(_read_reg_value(child, "DisplayName") or "").strip()
                    if not display_name:
                        continue
                    system_component = _read_reg_value(child, "SystemComponent")
                    if str(system_component or "").strip() == "1":
                        continue
                    uninstall_string = str(_read_reg_value(child, "UninstallString") or "").strip()
                    install_location = str(_read_reg_value(child, "InstallLocation") or "").strip()
                    display_icon = str(_read_reg_value(child, "DisplayIcon") or "").strip()
                    issue = _registry_entry_issue(uninstall_string, install_location, display_icon)
                    if not issue:
                        continue
                    version = str(_read_reg_value(child, "DisplayVersion") or "").strip()
                    publisher = str(_read_reg_value(child, "Publisher") or "").strip()
                    registry_path = f"{hive_name}\\{child_path}"
                    entry_id = f"{hive_name}|{view_flag}|{child_path}"
                    entries.append(
                        {
                            "id": entry_id,
                            "display_name": display_name,
                            "display_version": version,
                            "publisher": publisher,
                            "issue": issue,
                            "registry_path": registry_path,
                            "requires_admin": requires_admin,
                            "hive": hive_name,
                            "view_flag": view_flag,
                            "subkey_path": child_path,
                        }
                    )
    entries.sort(key=lambda item: (not item["requires_admin"], item["display_name"].lower()))
    return entries[:24]


def scan_optimizer_overview() -> dict[str, Any]:
    drives = _scan_drives()
    junk = _estimate_junk_files()
    idle_processes = _scan_idle_processes()
    stale_registry_entries = _scan_stale_uninstall_entries()
    recommendations: list[str] = []
    if junk["estimated_bytes"] > 512 * 1024 * 1024:
        recommendations.append("Temp cleanup can likely reclaim space right away.")
    if idle_processes:
        recommendations.append("Background processes are available to review before closing anything.")
    if stale_registry_entries:
        recommendations.append("Stale uninstall entries can be removed after review to tidy app listings.")
    if not recommendations:
        recommendations.append("Nothing urgent stands out right now. A light temp cleanup is still safe to run.")
    return {
        "scanned_at": _now_iso(),
        "drives": drives,
        "junk": junk,
        "idle_processes": idle_processes,
        "stale_registry_entries": stale_registry_entries,
        "recommendations": recommendations,
    }


def _delete_temp_files() -> dict[str, Any]:
    reclaimed_bytes = 0
    deleted_files = 0
    deleted_dirs = 0
    failures = 0
    cutoff = time.time() - TEMP_FILE_AGE_SECONDS

    for root in _unique_existing_paths(ALLOWED_TEMP_DIRECTORIES):
        for current_root, dirs, files in os.walk(root, topdown=False):
            for name in files:
                path = Path(current_root) / name
                try:
                    stat = path.stat()
                except OSError:
                    continue
                if stat.st_mtime > cutoff:
                    continue
                try:
                    reclaimed_bytes += int(stat.st_size)
                    path.unlink()
                    deleted_files += 1
                except OSError:
                    failures += 1
            for name in dirs:
                path = Path(current_root) / name
                try:
                    path.rmdir()
                    deleted_dirs += 1
                except OSError:
                    continue

    status = "completed" if failures == 0 else "partial"
    return {
        "id": "cleanup_junk_files",
        "label": "Clean temp and junk files",
        "status": status,
        "output": (
            f"Deleted {deleted_files} files and {deleted_dirs} empty folders. "
            f"Recovered about {_bytes_to_human(reclaimed_bytes)}."
            + ("" if failures == 0 else f" {failures} files were skipped because Windows or another app is still using them.")
        ),
        "reclaimed_bytes": reclaimed_bytes,
    }


def _close_idle_processes(process_ids: list[int]) -> dict[str, Any]:
    closed = 0
    failures: list[str] = []
    for pid in process_ids:
        try:
            process = subprocess.run(
                ["taskkill", "/PID", str(pid), "/F"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except Exception:
            failures.append(str(pid))
            continue
        if process.returncode == 0:
            closed += 1
        else:
            failures.append(str(pid))

    status = "completed" if not failures else ("partial" if closed else "failed")
    output = f"Closed {closed} selected background process" + ("" if closed == 1 else "es") + "."
    if failures:
        output += f" Could not close: {', '.join(failures[:8])}."
    return {
        "id": "close_idle_processes",
        "label": "Close selected background processes",
        "status": status,
        "output": output,
        "closed_count": closed,
    }


def _backup_directory() -> Path:
    backup_dir = runtime_data_dir() / "optimizer-registry-backups" / time.strftime("%Y%m%d-%H%M%S")
    backup_dir.mkdir(parents=True, exist_ok=True)
    return backup_dir


def _delete_registry_tree(root: int, subkey_path: str, view_flag: int) -> None:
    access = winreg.KEY_READ | winreg.KEY_WRITE | view_flag
    with winreg.OpenKey(root, subkey_path, 0, access) as key:
        while True:
            try:
                child_name = winreg.EnumKey(key, 0)
            except OSError:
                break
            _delete_registry_tree(root, f"{subkey_path}\\{child_name}", view_flag)
    winreg.DeleteKeyEx(root, subkey_path, access=view_flag, reserved=0)


def _remove_registry_entries_local(entries: list[dict[str, Any]]) -> dict[str, Any]:
    backup_dir = _backup_directory()
    removed = 0
    failures: list[str] = []
    for entry in entries:
        registry_path = entry["registry_path"]
        backup_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", entry["display_name"])[:80] or "entry"
        backup_file = backup_dir / f"{backup_name}.reg"
        subprocess.run(["reg", "export", registry_path, str(backup_file), "/y"], capture_output=True, text=True, timeout=20, check=False)
        root = winreg.HKEY_CURRENT_USER if entry["hive"] == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        try:
            _delete_registry_tree(root, entry["subkey_path"], int(entry["view_flag"]))
            removed += 1
        except OSError:
            failures.append(entry["display_name"])

    status = "completed" if not failures else ("partial" if removed else "failed")
    output = f"Removed {removed} stale uninstall entr" + ("y" if removed == 1 else "ies") + f". Backups were written to {backup_dir}."
    if failures:
        output += f" Could not remove: {', '.join(failures[:8])}."
    return {
        "id": "cleanup_stale_registry_entries",
        "label": "Remove stale uninstall entries",
        "status": status,
        "output": output,
        "removed_count": removed,
        "backup_dir": str(backup_dir),
    }


def _launch_elevated_registry_cleanup(entries: list[dict[str, Any]]) -> dict[str, Any]:
    backup_dir = _backup_directory()
    items = []
    for entry in entries:
        safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", entry["display_name"])[:80] or "entry"
        items.append(
            "  [PSCustomObject]@{ registry_path = '%s'; safe_name = '%s' }"
            % (entry["registry_path"].replace("'", "''"), safe_name.replace("'", "''"))
        )
    script = REGISTRY_CLEANUP_TEMPLATE.format(
        backup_root=str(backup_dir).replace("'", "''"),
        items=",\n".join(items),
        count=len(entries),
    )
    encoded = _encode_powershell(script)
    launcher = [
        "powershell",
        "-NoProfile",
        "-Command",
        f"Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -EncodedCommand {encoded}'",
    ]
    subprocess.run(launcher, capture_output=True, text=True, timeout=20, check=False)
    return {
        "id": "cleanup_stale_registry_entries",
        "label": "Remove stale uninstall entries",
        "status": "admin_requested",
        "output": (
            f"Requested admin approval to remove {len(entries)} machine-wide uninstall entr"
            + ("y" if len(entries) == 1 else "ies")
            + f". Backups will be written to {backup_dir}."
        ),
        "backup_dir": str(backup_dir),
        "admin_requested": True,
    }


def run_optimizer_tasks(
    *,
    run_junk_cleanup: bool = False,
    process_ids: list[int] | None = None,
    registry_entry_ids: list[str] | None = None,
) -> dict[str, Any]:
    process_ids = [int(pid) for pid in (process_ids or []) if str(pid).isdigit()]
    registry_entry_ids = [str(item) for item in (registry_entry_ids or []) if str(item).strip()]
    overview = scan_optimizer_overview()
    results: list[dict[str, Any]] = []

    if run_junk_cleanup:
        results.append(_delete_temp_files())

    if process_ids:
        available_process_ids = {int(item["pid"]) for item in overview["idle_processes"]}
        allowed = [pid for pid in process_ids if pid in available_process_ids]
        if allowed:
            results.append(_close_idle_processes(allowed))
        else:
            results.append(
                {
                    "id": "close_idle_processes",
                    "label": "Close selected background processes",
                    "status": "blocked",
                    "output": "None of the selected process ids are still valid idle-process candidates.",
                }
            )

    if registry_entry_ids:
        selected_entries = [item for item in overview["stale_registry_entries"] if item["id"] in set(registry_entry_ids)]
        if selected_entries:
            local_entries = [item for item in selected_entries if not item["requires_admin"]]
            admin_entries = [item for item in selected_entries if item["requires_admin"]]
            if local_entries:
                results.append(_remove_registry_entries_local(local_entries))
            if admin_entries:
                if _is_admin():
                    results.append(_remove_registry_entries_local(admin_entries))
                else:
                    results.append(_launch_elevated_registry_cleanup(admin_entries))
        else:
            results.append(
                {
                    "id": "cleanup_stale_registry_entries",
                    "label": "Remove stale uninstall entries",
                    "status": "blocked",
                    "output": "None of the selected uninstall entries are still present.",
                }
            )

    return {
        "ran_at": _now_iso(),
        "results": results,
        "overview": scan_optimizer_overview(),
    }
