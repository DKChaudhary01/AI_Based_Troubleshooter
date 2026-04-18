from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from runtime_paths import runtime_data_dir

try:
    import ctypes
except Exception:
    ctypes = None

try:
    import winsound
except Exception:
    winsound = None

STATE_PATH = runtime_data_dir() / "assistant_automations.json"
SCRIPT_DIR = runtime_data_dir() / "assistant_automation_scripts"
CREATE_NO_WINDOW = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
STATE_LOCK = threading.RLock()
SCHEDULER_POLL_SECONDS = 0.5
ENTRY_RETENTION_MINUTES = 15
_SCHEDULER_THREAD: threading.Thread | None = None


def _now_local() -> datetime:
    return datetime.now().astimezone()


def _quote_ps(value: str) -> str:
    return "'" + str(value or "").replace("'", "''") + "'"


def _load_state() -> dict[str, Any]:
    with STATE_LOCK:
        if not STATE_PATH.exists():
            return {"entries": []}
        try:
            payload = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {"entries": []}
        entries = payload.get("entries")
        if not isinstance(entries, list):
            return {"entries": []}
        return {"entries": [entry for entry in entries if isinstance(entry, dict)]}


def _save_state(state: dict[str, Any]) -> None:
    with STATE_LOCK:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _slugify(value: str, fallback: str = "automation") -> str:
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return text[:48] or fallback


def _schedule_title(kind: str) -> str:
    return {
        "timer": "CTRL+YOU Timer",
        "alarm": "CTRL+YOU Alarm",
        "routine": "CTRL+YOU Routine",
    }.get(kind, "CTRL+YOU")


def _parse_target_at(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        target = datetime.fromisoformat(text)
    except ValueError:
        return None
    now = _now_local()
    if target.tzinfo is None:
        target = target.replace(tzinfo=now.tzinfo)
    return target.astimezone(now.tzinfo)


def _entry_message(entry: dict[str, Any]) -> str:
    label = str(entry.get("label") or "").strip() or ("Alarm" if entry.get("kind") == "alarm" else "Timer")
    if str(entry.get("kind") or "") == "alarm":
        return f"{label} is going off."
    return f"{label} finished."


def _show_popup(title: str, message: str) -> None:
    if winsound is not None:
        try:
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
            time.sleep(0.08)
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass

    if ctypes is not None:
        try:
            flags = 0x40 | 0x00010000 | 0x00040000
            ctypes.windll.user32.MessageBoxW(None, message, title, flags)
            return
        except Exception:
            pass

    script = (
        "$ErrorActionPreference = 'SilentlyContinue'\n"
        "$wshell = New-Object -ComObject WScript.Shell\n"
        f"$null = $wshell.Popup({_quote_ps(message)}, 0, {_quote_ps(title)}, 0x40)\n"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", script],
            cwd=runtime_data_dir(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=False,
        )
    except Exception:
        pass


def _notify_entry(entry: dict[str, Any]) -> None:
    title = _schedule_title(str(entry.get("kind") or ""))
    message = _entry_message(entry)
    thread = threading.Thread(
        target=_show_popup,
        args=(title, message),
        name=f"ctrl-you-alert-{entry.get('id', 'entry')}",
        daemon=True,
    )
    thread.start()


def _write_script_file(entry_id: str, script_body: str) -> Path:
    SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    path = SCRIPT_DIR / f"{entry_id}.ps1"
    path.write_text(script_body, encoding="utf-8")
    return path


def _task_exists(task_name: str) -> bool:
    completed = subprocess.run(
        ["schtasks", "/Query", "/TN", task_name],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    return completed.returncode == 0


def _scheduler_loop() -> None:
    while True:
        due_entries: list[dict[str, Any]] = []
        now = _now_local()
        state = _load_state()
        entries = list(state.get("entries", []))
        changed = False

        for entry in entries:
            kind = str(entry.get("kind") or "")
            if kind not in {"timer", "alarm"}:
                continue
            if str(entry.get("status") or "scheduled") != "scheduled":
                continue
            target_at = _parse_target_at(entry.get("target_at", ""))
            if target_at is None:
                entry["status"] = "invalid"
                entry["notified_at"] = now.isoformat()
                changed = True
                continue
            if target_at <= now:
                entry["status"] = "completed"
                entry["notified_at"] = now.isoformat()
                due_entries.append(dict(entry))
                changed = True

        if changed:
            _save_state({"entries": entries})

        for entry in due_entries:
            _notify_entry(entry)

        time.sleep(SCHEDULER_POLL_SECONDS)


def ensure_scheduler_running() -> None:
    global _SCHEDULER_THREAD
    thread = _SCHEDULER_THREAD
    if thread is not None and thread.is_alive():
        return
    thread = threading.Thread(target=_scheduler_loop, name="ctrl-you-clock-service", daemon=True)
    thread.start()
    _SCHEDULER_THREAD = thread


def _create_scheduled_task(task_name: str, schedule_kind: str, time_hhmm: str, days: list[str], script_path: Path) -> None:
    command = [
        "schtasks",
        "/Create",
        "/TN",
        task_name,
        "/TR",
        f'powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{script_path}"',
        "/ST",
        time_hhmm,
        "/F",
    ]

    if schedule_kind == "daily":
        command.extend(["/SC", "DAILY"])
    else:
        task_days = ",".join(days or ["MON"])
        command.extend(["/SC", "WEEKLY", "/D", task_days])

    completed = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    if completed.returncode != 0:
        message = (completed.stdout or completed.stderr or "").strip() or "Scheduled task creation failed."
        raise RuntimeError(message)


def _delete_scheduled_task(task_name: str) -> None:
    subprocess.run(
        ["schtasks", "/Delete", "/TN", task_name, "/F"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def _cleanup_state_entries() -> list[dict[str, Any]]:
    ensure_scheduler_running()
    state = _load_state()
    entries: list[dict[str, Any]] = []
    now = _now_local()
    for entry in state.get("entries", []):
        kind = str(entry.get("kind") or "")
        if kind in {"timer", "alarm"}:
            target_at = _parse_target_at(entry.get("target_at", ""))
            status = str(entry.get("status") or "scheduled").strip().lower() or "scheduled"
            if status == "scheduled":
                entries.append(entry)
                continue
            if target_at and target_at >= now - timedelta(minutes=ENTRY_RETENTION_MINUTES):
                entries.append(entry)
            continue

        task_name = str(entry.get("task_name") or "").strip()
        if task_name and _task_exists(task_name):
            entries.append(entry)

    _save_state({"entries": entries})
    return entries


def _store_entry(entry: dict[str, Any]) -> dict[str, Any]:
    state = _load_state()
    entries = [item for item in state.get("entries", []) if str(item.get("id")) != str(entry.get("id"))]
    entries.insert(0, entry)
    _save_state({"entries": entries[:80]})
    return entry


def create_timer(seconds: int, label: str = "") -> dict[str, Any]:
    ensure_scheduler_running()
    wait_seconds = max(1, int(seconds))
    now = _now_local()
    target_at = now + timedelta(seconds=wait_seconds)
    display_label = str(label or "").strip() or "Timer"
    entry = {
        "id": f"timer-{uuid.uuid4().hex[:10]}",
        "kind": "timer",
        "label": display_label,
        "created_at": now.isoformat(),
        "target_at": target_at.isoformat(),
        "status": "scheduled",
        "delivery": "clock-service",
    }
    _store_entry(entry)
    duration_text = f"{wait_seconds} second{'s' if wait_seconds != 1 else ''}"
    if display_label == "Timer":
        message = f"Started a timer for {duration_text}."
    else:
        message = f"Started a timer for {duration_text} named {display_label}."
    return {
        "entry": entry,
        "message": message,
    }


def create_alarm(target_at_iso: str, label: str = "") -> dict[str, Any]:
    ensure_scheduler_running()
    now = _now_local()
    try:
        target_at = datetime.fromisoformat(target_at_iso)
    except ValueError as exc:
        raise RuntimeError("Alarm time could not be parsed safely.") from exc

    if target_at.tzinfo is None:
        target_at = target_at.replace(tzinfo=now.tzinfo)
    target_at = target_at.astimezone(now.tzinfo)
    if target_at <= now:
        target_at = target_at + timedelta(days=1)

    display_label = str(label or "").strip() or "Alarm"
    entry = {
        "id": f"alarm-{uuid.uuid4().hex[:10]}",
        "kind": "alarm",
        "label": display_label,
        "created_at": now.isoformat(),
        "target_at": target_at.isoformat(),
        "status": "scheduled",
        "delivery": "clock-service",
    }
    _store_entry(entry)
    return {
        "entry": entry,
        "message": f"Alarm set for {target_at.strftime('%I:%M %p on %d %b')}.",
    }


def create_routine(
    *,
    label: str,
    schedule_kind: str,
    time_hhmm: str,
    days: list[str],
    script_body: str,
    action_label: str,
) -> dict[str, Any]:
    normalized_schedule = "weekly" if str(schedule_kind or "").strip().lower() == "weekly" else "daily"
    normalized_label = str(label or "").strip() or action_label or "Routine"
    entry_id = f"routine-{uuid.uuid4().hex[:10]}"
    task_name = rf"CTRL+YOU\{_slugify(normalized_label, 'routine')}-{entry_id[-4:]}"
    script_path = _write_script_file(entry_id, script_body)
    normalized_days = [str(day or "").strip().upper()[:3] for day in days if str(day or "").strip()]
    if normalized_schedule == "weekly" and not normalized_days:
        normalized_days = ["MON"]

    _create_scheduled_task(task_name, normalized_schedule, time_hhmm, normalized_days, script_path)
    entry = {
        "id": entry_id,
        "kind": "routine",
        "label": normalized_label,
        "created_at": _now_local().isoformat(),
        "task_name": task_name,
        "schedule_kind": normalized_schedule,
        "time_hhmm": time_hhmm,
        "days": normalized_days,
        "status": "scheduled",
        "action_label": action_label,
        "script_path": str(script_path),
    }
    _store_entry(entry)
    if normalized_schedule == "weekly":
        day_text = ", ".join(normalized_days)
        message = f"Routine '{normalized_label}' will run every {day_text} at {time_hhmm}."
    else:
        message = f"Routine '{normalized_label}' will run every day at {time_hhmm}."
    return {"entry": entry, "message": message}


def list_automations(kind: str = "") -> dict[str, Any]:
    normalized_kind = str(kind or "").strip().lower()
    entries = _cleanup_state_entries()
    if normalized_kind:
        entries = [entry for entry in entries if str(entry.get("kind") or "").lower() == normalized_kind]
    return {"entries": entries}


def cancel_automation(kind: str = "", query: str = "") -> dict[str, Any]:
    normalized_kind = str(kind or "").strip().lower()
    normalized_query = str(query or "").strip().lower()
    entries = _cleanup_state_entries()
    candidates = entries
    if normalized_kind:
        candidates = [entry for entry in candidates if str(entry.get("kind") or "").lower() == normalized_kind]
    if normalized_query and normalized_query not in {"last", "latest"}:
        candidates = [
            entry for entry in candidates
            if normalized_query in str(entry.get("label") or "").lower()
            or normalized_query in str(entry.get("id") or "").lower()
            or normalized_query in str(entry.get("action_label") or "").lower()
        ]
    if not candidates:
        raise RuntimeError("No matching timer, alarm, or routine was found.")

    target = candidates[0]
    kind_value = str(target.get("kind") or "")
    if kind_value in {"timer", "alarm"}:
        pid = int(target.get("pid") or 0)
        if pid > 0:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
    elif kind_value == "routine":
        task_name = str(target.get("task_name") or "").strip()
        if task_name:
            _delete_scheduled_task(task_name)
        script_path = str(target.get("script_path") or "").strip()
        if script_path:
            try:
                Path(script_path).unlink(missing_ok=True)
            except Exception:
                pass

    remaining = [entry for entry in entries if str(entry.get("id")) != str(target.get("id"))]
    _save_state({"entries": remaining})
    return {
        "entry": target,
        "message": f"Cancelled {kind_value or 'automation'} '{target.get('label') or target.get('id')}'.",
    }
