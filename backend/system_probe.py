from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from typing import Any

from runtime_paths import executable_dir, source_dir

PROJECT_ROOT = executable_dir().parent if getattr(sys, "frozen", False) else source_dir().parent
CPU_CACHE_TTL_SECONDS = 5.0
_CPU_SNAPSHOT_CACHE: dict[str, Any] = {"captured_at": 0.0, "value": None}
RUNTIME_CHECKS: list[dict[str, Any]] = [
    {"key": "nodejs", "name": "Node.js", "command": ["node", "--version"]},
    {"key": "python", "name": "Python", "command": ["python", "--version"]},
    {"key": "rust", "name": "Rust", "command": ["rustc", "--version"]},
    {"key": "java", "name": "Java", "command": ["java", "--version"]},
    {"key": "go", "name": "Go", "command": ["go", "version"]},
    {"key": "docker", "name": "Docker", "command": ["docker", "--version"]},
    {"key": "git", "name": "Git", "command": ["git", "--version"]},
    {"key": "ruby", "name": "Ruby", "command": ["ruby", "--version"]},
]
INSTALLABLE_RUNTIME_KEYS = {"nodejs", "python", "rust", "java", "go", "docker", "git", "ruby"}


def format_uptime(total_seconds: float) -> str:
    remaining = int(max(total_seconds, 0))
    hours, remainder = divmod(remaining, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


def bytes_to_human(value: int) -> str:
    size = float(max(value, 0))
    units = ["B", "KB", "MB", "GB", "TB"]
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def clamp_percent(value: float) -> int:
    return max(0, min(100, int(round(value))))


def run_command(command: list[str], timeout: float = 2.0, *, first_line: bool = True) -> str:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            cwd=PROJECT_ROOT,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return ""

    output = (completed.stdout or completed.stderr).strip()
    if not output:
        return ""
    if first_line:
        return output.splitlines()[0].strip()
    return output


def _probe_windows_cpu_snapshot() -> dict[str, Any] | None:
    cached_value = _CPU_SNAPSHOT_CACHE.get("value")
    cached_at = float(_CPU_SNAPSHOT_CACHE.get("captured_at") or 0.0)
    if cached_value and (time.monotonic() - cached_at) < CPU_CACHE_TTL_SECONDS:
        return dict(cached_value)

    script = r"""$cpu = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue
if (-not $cpu) { exit 0 }
$first = $cpu | Select-Object -First 1
[PSCustomObject]@{
  model = $first.Name
  cores = [int](($cpu | Measure-Object -Property NumberOfCores -Sum).Sum)
  threads = [int](($cpu | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum)
  max_clock = [int]$first.MaxClockSpeed
  load = [int][math]::Round((($cpu | Measure-Object -Property LoadPercentage -Average).Average))
} | ConvertTo-Json -Compress"""
    output = run_command(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        timeout=6.0,
        first_line=False,
    )
    if not output:
        return None

    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        return None

    snapshot = {
        "model": str(parsed.get("model") or "").strip(),
        "cores": int(parsed.get("cores") or 0),
        "threads": int(parsed.get("threads") or 0),
        "max_clock": int(parsed.get("max_clock") or 0),
        "usage_percent": clamp_percent(float(parsed.get("load") or 0)),
    }
    _CPU_SNAPSHOT_CACHE["captured_at"] = time.monotonic()
    _CPU_SNAPSHOT_CACHE["value"] = dict(snapshot)
    return snapshot


def probe_memory_snapshot() -> dict[str, Any]:
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        total = int(status.ullTotalPhys)
        free = int(status.ullAvailPhys)
        used = total - free
        percent = int(status.dwMemoryLoad)
        return {"total": total, "used": used, "free": free, "percent": percent}

    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
        total_pages = os.sysconf("SC_PHYS_PAGES")
        available_pages = os.sysconf("SC_AVPHYS_PAGES")
        total = int(page_size * total_pages)
        free = int(page_size * available_pages)
        used = total - free
        percent = clamp_percent((used / total) * 100 if total else 0)
        return {"total": total, "used": used, "free": free, "percent": percent}
    except (AttributeError, OSError, ValueError):
        return {"total": 0, "used": 0, "free": 0, "percent": 0}


def probe_cpu_usage_percent() -> int:
    if os.name == "nt":
        snapshot = _probe_windows_cpu_snapshot()
        if snapshot is not None:
            return int(snapshot.get("usage_percent") or 0)
        return 0

    try:
        load_avg = os.getloadavg()[0]
        cpu_count = os.cpu_count() or 1
        return clamp_percent((load_avg / cpu_count) * 100)
    except (AttributeError, OSError):
        return 0


def probe_cpu_details() -> dict[str, Any]:
    threads = os.cpu_count() or 1
    cores = threads
    model = platform.processor() or "Unknown CPU"
    freq = "Unknown"

    if os.name == "nt":
        snapshot = _probe_windows_cpu_snapshot()
        if snapshot is not None:
            if snapshot.get("model"):
                model = str(snapshot["model"])
            if int(snapshot.get("cores") or 0) > 0:
                cores = int(snapshot["cores"])
            if int(snapshot.get("threads") or 0) > 0:
                threads = int(snapshot["threads"])
            if int(snapshot.get("max_clock") or 0) > 0:
                freq = f"{int(snapshot['max_clock']) / 1000:.2f} GHz"

    return {
        "model": model,
        "cores": cores,
        "threads": threads,
        "freq": freq,
        "usage_percent": probe_cpu_usage_percent(),
    }


def probe_runtime_versions() -> list[dict[str, str]]:
    runtime_info: list[dict[str, str]] = []
    for runtime in RUNTIME_CHECKS:
        key = str(runtime["key"])
        name = str(runtime["name"])
        command = list(runtime["command"])
        binary = command[0]
        if name == "Python":
            runtime_info.append({
                "key": key,
                "name": name,
                "version": platform.python_version(),
                "status": "ok",
                "install_key": key if key in INSTALLABLE_RUNTIME_KEYS else "",
            })
            continue
        if not shutil.which(binary):
            runtime_info.append({
                "key": key,
                "name": name,
                "version": "not found",
                "status": "missing",
                "install_key": key if key in INSTALLABLE_RUNTIME_KEYS else "",
            })
            continue
        version = run_command(command)
        runtime_info.append({
            "key": key,
            "name": name,
            "version": version or "unknown",
            "status": "ok" if version else "missing",
            "install_key": key if key in INSTALLABLE_RUNTIME_KEYS else "",
        })
    return runtime_info


def load_package_versions() -> list[dict[str, str]]:
    package_files = [PROJECT_ROOT / "frontend" / "package.json", PROJECT_ROOT / "package.json"]
    versions: dict[str, str] = {}
    for file_path in package_files:
        if not file_path.exists():
            continue
        data = json.loads(file_path.read_text(encoding="utf-8"))
        versions.update(data.get("dependencies", {}))
        versions.update(data.get("devDependencies", {}))

    priority = [
        "react",
        "react-dom",
        "vite",
        "tailwindcss",
        "react-router-dom",
        "framer-motion",
        "lucide-react",
        "@tauri-apps/cli",
    ]
    packages: list[dict[str, str]] = []
    seen: set[str] = set()

    for name in priority:
        if name in versions:
            packages.append({"name": name, "version": versions[name].lstrip("^~")})
            seen.add(name)

    for name in sorted(versions):
        if name in seen or len(packages) >= 10:
            continue
        packages.append({"name": name, "version": versions[name].lstrip("^~")})

    return packages[:10]


def collect_environment_rows() -> list[dict[str, str]]:
    keys = ["NODE_ENV", "COMSPEC", "SHELL", "USERNAME", "USER", "VIRTUAL_ENV", "TERM", "PYTHONPATH"]
    rows: list[dict[str, str]] = [{"key": "PLATFORM", "value": platform.platform()[:80]}]
    for key in keys:
        value = os.environ.get(key)
        if not value:
            continue
        rows.append({"key": key, "value": value[:80]})
    return rows


def build_os_info(service_start_monotonic: float) -> dict[str, Any]:
    uptime_seconds = time.monotonic() - service_start_monotonic
    return {
        "name": f"{platform.system()} {platform.release()}",
        "kernel": platform.version()[:80],
        "arch": platform.machine(),
        "uptime": format_uptime(uptime_seconds),
    }


def build_memory_info() -> dict[str, Any]:
    memory_snapshot = probe_memory_snapshot()
    return {
        "total": bytes_to_human(memory_snapshot["total"]),
        "used": bytes_to_human(memory_snapshot["used"]),
        "free": bytes_to_human(memory_snapshot["free"]),
        "percent": memory_snapshot["percent"],
    }


def build_cpu_info() -> dict[str, Any]:
    cpu_details = probe_cpu_details()
    return {
        "model": cpu_details["model"],
        "cores": cpu_details["cores"],
        "threads": cpu_details["threads"],
        "freq": cpu_details["freq"],
        "usage_percent": cpu_details["usage_percent"],
    }


def build_system_info(service_start_monotonic: float) -> dict[str, Any]:
    return {
        "os": build_os_info(service_start_monotonic),
        "cpu": build_cpu_info(),
        "memory": build_memory_info(),
        "runtime": probe_runtime_versions(),
        "npm_packages": load_package_versions(),
        "env": collect_environment_rows(),
    }
