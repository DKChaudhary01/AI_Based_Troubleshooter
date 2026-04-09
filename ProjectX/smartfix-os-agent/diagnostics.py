import json
import re
import shutil
import socket
import subprocess
from pathlib import Path

try:
    import psutil
except ImportError:
    psutil = None

try:
    import winreg
except ImportError:
    winreg = None


def get_health():
    if psutil:
        cpu = psutil.cpu_percent(interval=0.4)
        ram = psutil.virtual_memory().percent
        disk = psutil.disk_usage("C:\\").percent
    else:
        cpu = -1
        ram = -1
        total, used, _ = shutil.disk_usage("C:\\")
        disk = (used / total) * 100

    return {
        "cpu": round(cpu, 2),
        "ram": round(ram, 2),
        "disk": round(disk, 2),
    }


def _cim_startup_apps():
    ps_script = (
        "Get-CimInstance Win32_StartupCommand "
        "| Select-Object Name, Command, Location, User "
        "| ConvertTo-Json -Depth 3"
    )

    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return []

        raw = json.loads(result.stdout)
        rows = raw if isinstance(raw, list) else [raw]

        apps = []
        for row in rows:
            apps.append(
                {
                    "name": (row.get("Name") or "Unknown").strip(),
                    "command": (row.get("Command") or "").strip(),
                    "location": (row.get("Location") or "").strip(),
                    "user": (row.get("User") or "").strip(),
                }
            )
        return apps
    except Exception:
        return []


def _registry_startup_apps():
    if winreg is None:
        return []

    paths = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKCU Run"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKLM Run"),
    ]

    apps = []
    for hive, subkey, label in paths:
        try:
            key = winreg.OpenKey(hive, subkey)
        except OSError:
            continue

        i = 0
        while True:
            try:
                name, value, _ = winreg.EnumValue(key, i)
                apps.append(
                    {
                        "name": str(name).strip() or "Unknown",
                        "command": str(value).strip(),
                        "location": label,
                        "user": "Current/UserScope",
                    }
                )
                i += 1
            except OSError:
                break

    return apps


def _startup_folder_apps():
    startup_dirs = [
        Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup",
        Path(r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\StartUp"),
    ]

    apps = []
    for folder in startup_dirs:
        if not folder.exists():
            continue
        for item in folder.iterdir():
            if item.is_file():
                apps.append(
                    {
                        "name": item.stem,
                        "command": str(item),
                        "location": f"Startup Folder ({folder.name})",
                        "user": "Current/UserScope",
                    }
                )

    return apps


def get_startup_apps(limit: int = 20):
    rows = _cim_startup_apps()
    if not rows:
        rows = _registry_startup_apps() + _startup_folder_apps()

    seen = set()
    apps = []
    for row in rows:
        name = (row.get("name") or "Unknown").strip()
        command = (row.get("command") or "").strip()
        location = (row.get("location") or "").strip()
        user = (row.get("user") or "").strip()

        key = (name.lower(), command.lower())
        if key in seen:
            continue
        seen.add(key)

        apps.append(
            {
                "name": name,
                "command": command,
                "location": location,
                "user": user,
            }
        )

    apps.sort(key=lambda x: x["name"].lower())
    return apps[:limit]


def recommend_heavy_startup_apps(startup_apps, top_n: int = 5):
    if not psutil or not startup_apps:
        return []

    process_rows = []
    for proc in psutil.process_iter(["name", "memory_info"]):
        try:
            name = (proc.info.get("name") or "").strip()
            if not name:
                continue
            rss_bytes = int(proc.info["memory_info"].rss)
            process_rows.append(
                {
                    "name": name,
                    "name_l": name.lower(),
                    "rss_mb": round(rss_bytes / (1024 * 1024), 1),
                }
            )
        except Exception:
            continue

    heavy = []
    for app in startup_apps:
        app_name = app["name"]
        tokens = [t.lower() for t in re.split(r"[^A-Za-z0-9]+", app_name) if len(t) >= 3]

        matched = None
        for proc in process_rows:
            if any(tok in proc["name_l"] for tok in tokens):
                if matched is None or proc["rss_mb"] > matched["rss_mb"]:
                    matched = proc

        if matched and matched["rss_mb"] >= 150:
            heavy.append({"app": app_name, "rss_mb": matched["rss_mb"]})

    heavy.sort(key=lambda x: x["rss_mb"], reverse=True)
    return heavy[:top_n]


def has_internet(timeout: float = 2.5):
    try:
        sock = socket.create_connection(("1.1.1.1", 53), timeout=timeout)
        sock.close()
        return True
    except OSError:
        return False


def auto_diagnose_issues():
    health = get_health()
    startup_apps = get_startup_apps(limit=50)
    heavy = recommend_heavy_startup_apps(startup_apps, top_n=6)
    online = has_internet()

    findings = []

    if health["cpu"] >= 85:
        findings.append(
            {
                "title": "High CPU usage detected",
                "signature": "auto_cpu_high",
                "recommendations": [
                    "Open Task Manager and sort by CPU to close non-essential high-CPU apps.",
                    "Disable non-essential startup apps and reboot.",
                ],
            }
        )

    if health["ram"] >= 85:
        findings.append(
            {
                "title": "High RAM usage detected",
                "signature": "auto_ram_high",
                "recommendations": [
                    "Close memory-heavy apps and browser tabs.",
                    "Disable non-essential startup apps from Task Manager > Startup Apps.",
                ],
            }
        )

    if health["disk"] >= 90:
        findings.append(
            {
                "title": "Low free disk space detected",
                "signature": "auto_disk_low",
                "recommendations": [
                    "Run Disk Cleanup and delete temporary files.",
                    "Uninstall unused software and move large files to another drive.",
                ],
            }
        )

    if len(startup_apps) >= 10:
        recs = [
            f"{len(startup_apps)} startup entries found; disable non-essential ones to reduce boot time.",
            "Open Task Manager > Startup Apps and disable High impact apps first.",
        ]
        if heavy:
            names = ", ".join([x["app"] for x in heavy[:4]])
            recs.append(f"Likely heavy startup-related apps: {names}.")

        findings.append(
            {
                "title": "Startup load is high",
                "signature": "auto_startup_bloat",
                "recommendations": recs,
            }
        )

    if not online:
        findings.append(
            {
                "title": "No internet connectivity detected",
                "signature": "auto_network_offline",
                "recommendations": [
                    "Check Wi-Fi/Ethernet adapter status and reconnect network.",
                    "Run ipconfig /flushdns and ipconfig /renew.",
                ],
            }
        )

    return {
        "health": health,
        "startup_apps": startup_apps,
        "heavy_startup": heavy,
        "is_online": online,
        "findings": findings,
    }
