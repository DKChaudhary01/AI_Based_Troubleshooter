from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent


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


def run_command(command: list[str], timeout: float = 2.0) -> str:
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
    return output.splitlines()[0].strip() if output else ""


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
        output = run_command(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average",
            ]
        )
        try:
            return clamp_percent(float(output))
        except ValueError:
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
        cpu_name = run_command(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)",
            ]
        )
        core_count = run_command(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum",
            ]
        )
        thread_count = run_command(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum",
            ]
        )
        max_clock = run_command(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty MaxClockSpeed)",
            ]
        )

        if cpu_name:
            model = cpu_name
        if core_count.isdigit():
            cores = int(core_count)
        if thread_count.isdigit():
            threads = int(thread_count)
        if max_clock.isdigit():
            freq = f"{int(max_clock) / 1000:.2f} GHz"

    return {
        "model": model,
        "cores": cores,
        "threads": threads,
        "freq": freq,
        "usage_percent": probe_cpu_usage_percent(),
    }


def probe_runtime_versions() -> list[dict[str, str]]:
    checks = [
        ("Node.js", ["node", "--version"]),
        ("Python", ["python", "--version"]),
        ("Rust", ["rustc", "--version"]),
        ("Java", ["java", "--version"]),
        ("Go", ["go", "version"]),
        ("Docker", ["docker", "--version"]),
        ("Git", ["git", "--version"]),
        ("Ruby", ["ruby", "--version"]),
    ]
    runtime_info: list[dict[str, str]] = []
    for name, command in checks:
        binary = command[0]
        if name == "Python":
            runtime_info.append({"name": name, "version": platform.python_version(), "status": "ok"})
            continue
        if not shutil.which(binary):
            runtime_info.append({"name": name, "version": "not found", "status": "missing"})
            continue
        version = run_command(command)
        runtime_info.append({"name": name, "version": version or "unknown", "status": "ok" if version else "missing"})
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


def build_system_info(service_start_monotonic: float) -> dict[str, Any]:
    memory_snapshot = probe_memory_snapshot()
    cpu_details = probe_cpu_details()
    uptime_seconds = time.monotonic() - service_start_monotonic

    return {
        "os": {
            "name": f"{platform.system()} {platform.release()}",
            "kernel": platform.version()[:80],
            "arch": platform.machine(),
            "uptime": format_uptime(uptime_seconds),
        },
        "cpu": {
            "model": cpu_details["model"],
            "cores": cpu_details["cores"],
            "threads": cpu_details["threads"],
            "freq": cpu_details["freq"],
            "usage_percent": cpu_details["usage_percent"],
        },
        "memory": {
            "total": bytes_to_human(memory_snapshot["total"]),
            "used": bytes_to_human(memory_snapshot["used"]),
            "free": bytes_to_human(memory_snapshot["free"]),
            "percent": memory_snapshot["percent"],
        },
        "runtime": probe_runtime_versions(),
        "npm_packages": load_package_versions(),
        "env": collect_environment_rows(),
    }
