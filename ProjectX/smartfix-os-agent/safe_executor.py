import ast
import json
import os
import shlex
import subprocess

SAFE_MAP = {
    "flush dns": {"kind": "cmd", "command": ["ipconfig", "/flushdns"]},
    "renew ip": {"kind": "cmd", "command": ["ipconfig", "/renew"]},
    "release ip": {"kind": "cmd", "command": ["ipconfig", "/release"]},
    "winsock reset": {"kind": "cmd", "command": ["netsh", "winsock", "reset"]},
    "sfc": {"kind": "cmd", "command": ["sfc", "/scannow"]},
    "disk cleanup": {"kind": "cmd", "command": ["cleanmgr"]},
    "startup apps": {"kind": "cmd", "command": ["cmd", "/c", "start", "ms-settings:startupapps"]},
    "task manager": {"kind": "cmd", "command": ["taskmgr"]},
    "uninstall unused software": {"kind": "cmd", "command": ["control", "appwiz.cpl"]},
}


def _coerce_action_string(text: str):
    stripped = text.strip()
    if not stripped:
        return stripped

    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            try:
                return ast.literal_eval(stripped)
            except Exception:
                return stripped
    return stripped


def normalize_action(action):
    if isinstance(action, str):
        action = _coerce_action_string(action)

    if isinstance(action, dict):
        label = action.get("label") or action.get("reason") or action.get("command") or "Suggested action"
        command = action.get("command", "")
        kind = str(action.get("kind", "manual"))
        if kind == "powershell" and isinstance(command, str):
            lowered = command.strip().lower()
            if lowered.startswith("powershell "):
                parts = shlex.split(command, posix=False)
                for idx, part in enumerate(parts):
                    if part.lower() == "-command" and idx + 1 < len(parts):
                        command = parts[idx + 1]
                        if isinstance(command, str) and len(command) >= 2 and command[0] == command[-1] and command[0] in (chr(34), chr(39)):
                            command = command[1:-1]
                        break
        return {
            "label": str(label),
            "kind": kind,
            "command": command,
            "requires_admin": bool(action.get("requires_admin", False)),
        }

    text = str(action).strip()
    lowered = text.lower()
    for key, value in SAFE_MAP.items():
        if key in lowered:
            return {
                "label": text,
                "kind": value["kind"],
                "command": value["command"],
                "requires_admin": False,
            }

    return {
        "label": text,
        "kind": "manual",
        "command": "",
        "requires_admin": False,
    }


def _run_shell_command(action, as_admin=False):
    kind = action["kind"]
    command = action["command"]

    if kind == "cmd":
        command_list = command if isinstance(command, list) else str(command).split()
        if (
            len(command_list) >= 4
            and command_list[0].lower() == "cmd"
            and command_list[1].lower() == "/c"
            and command_list[2].lower() == "start"
        ):
            target = command_list[-1]
            if isinstance(target, str) and target.startswith(("http://", "https://", "ms-settings:")):
                os.startfile(target)
                return {
                    "executed": True,
                    "command": target,
                    "message": f"Opened: {target}",
                    "code": 0,
                    "admin_requested": as_admin,
                }
        result = subprocess.run(command_list, capture_output=True, text=True, timeout=60, check=False)
        output = (result.stdout or result.stderr or "").strip()
        return {
            "executed": True,
            "command": " ".join(command_list),
            "message": output[:500] if output else "Command executed.",
            "code": result.returncode,
            "admin_requested": as_admin,
        }

    if kind == "powershell":
        ps_command = command if isinstance(command, str) else " ".join(command)
        async_markers = ("Invoke-WebRequest", "Start-BitsTransfer", "Start-Process", "curl ", "wget ")
        should_detach = any(marker in ps_command for marker in async_markers)
        if as_admin:
            quoted = ps_command.replace("'", "''")
            launcher = [
                "powershell",
                "-NoProfile",
                "-Command",
                f"Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -Command {quoted}'",
            ]
            subprocess.run(launcher, capture_output=True, text=True, timeout=20, check=False)
            return {
                "executed": True,
                "command": ps_command,
                "message": "Requested elevated PowerShell execution. Confirm the UAC prompt if it appears.",
                "code": 0,
                "admin_requested": True,
            }

        if should_detach:
            subprocess.Popen(["powershell", "-NoProfile", "-Command", ps_command])
            return {
                "executed": True,
                "command": ps_command,
                "message": "Started PowerShell action in the background.",
                "code": 0,
                "admin_requested": False,
            }

        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_command],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        output = (result.stdout or result.stderr or "").strip()
        return {
            "executed": True,
            "command": ps_command,
            "message": output[:500] if output else "PowerShell command executed.",
            "code": result.returncode,
            "admin_requested": False,
        }

    return {
        "executed": False,
        "command": None,
        "message": "This action is manual-only and cannot be auto-executed safely.",
        "admin_requested": as_admin,
    }


def run_safe(action):
    normalized = normalize_action(action)
    if normalized["kind"] == "manual":
        return {
            "executed": False,
            "command": None,
            "message": "No safe auto-command mapped. Review the manual step in the logs.",
            "admin_requested": False,
        }

    try:
        return _run_shell_command(normalized, as_admin=False)
    except Exception as ex:
        return {
            "executed": False,
            "command": normalized.get("command"),
            "message": f"Execution failed: {ex}",
            "admin_requested": False,
        }


def run_safe_as_admin(action):
    normalized = normalize_action(action)
    if normalized["kind"] == "manual":
        return {
            "executed": False,
            "command": None,
            "message": "Manual-only action. No elevated command could be extracted.",
            "admin_requested": True,
        }

    try:
        if normalized["kind"] == "cmd":
            cmd_text = " ".join(normalized["command"]) if isinstance(normalized["command"], list) else str(normalized["command"])
            launcher = [
                "powershell",
                "-NoProfile",
                "-Command",
                f"Start-Process cmd -Verb RunAs -ArgumentList '/c {cmd_text}'",
            ]
            subprocess.run(launcher, capture_output=True, text=True, timeout=20, check=False)
            return {
                "executed": True,
                "command": cmd_text,
                "message": "Requested elevated command execution. Confirm the UAC prompt if it appears.",
                "code": 0,
                "admin_requested": True,
            }

        return _run_shell_command(normalized, as_admin=True)
    except Exception as ex:
        return {
            "executed": False,
            "command": normalized.get("command"),
            "message": f"Elevated execution failed: {ex}",
            "admin_requested": True,
        }
