from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from actions import catalog_for_prompt, normalize_known_app_name, normalize_media_platform, public_action
from assistant_store import seed_action, top_actions
from issue_profiles import ISSUE_PROFILES, detect_issue_signature, get_issue_profile
from system_probe import build_system_info

try:
    from google import genai
    from google.genai import errors as genai_errors
    from google.genai import types as genai_types
except Exception:
    genai = None
    genai_errors = None
    genai_types = None

MODEL = os.getenv("CTRL_YOU_GEMINI_MODEL", "gemini-2.5-flash")
CONFIG_NAMES = ("config.local.json", "config.json")
SYSTEM_SNAPSHOT_TTL_SECONDS = 8.0
AUTO_RUN_KINDS = {"local", "cmd", "uri", "url", "powershell", "media"}
AUTO_RUN_RISKS = {"none", "low"}
_SYSTEM_SNAPSHOT_CACHE: dict[str, Any] | None = None
_SYSTEM_SNAPSHOT_CACHE_AT = 0.0

VOLUME_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:set|change|make|keep|turn|adjust)?\s*"
    r"(?:the\s*)?(?:volume|sound)(?:\s+level)?\s*(?:to|at)?\s*(\d{1,3})\s*(?:%|percent)?\s*$",
    re.IGNORECASE,
)
BRIGHTNESS_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:set|change|make|keep|turn|adjust)?\s*"
    r"(?:the\s*)?(?:brightness|screen brightness|display brightness)\s*(?:to|at)?\s*(\d{1,3})\s*(?:%|percent)?\s*$",
    re.IGNORECASE,
)
OPEN_REQUEST_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:open|launch|start)\s+(?P<target>.+?)\s*$",
    re.IGNORECASE,
)
CAMERA_PATTERN = re.compile(r"\b(?:camera|webcam)\b", re.IGNORECASE)
MICROPHONE_PATTERN = re.compile(r"\b(?:microphone|mic)\b", re.IGNORECASE)
DRIVER_PATTERN = re.compile(r"\bdriver(?:s)?\b", re.IGNORECASE)
ACCESS_PATTERN = re.compile(r"\b(?:privacy|permission|permissions|access|allow|enable|turn on|unblock)\b", re.IGNORECASE)
GREETING_PATTERN = re.compile(r"^(?:hi|hello|hey|hii+|heyy+|yo|hola|sup|good morning|good evening|good afternoon)\b[!. ]*$", re.IGNORECASE)
MEDIA_PLAY_PATTERN = re.compile(
    r"\b(?:play|watch|listen to|open)\s+(?P<query>.+?)\s+(?:on|in|using)\s+(?P<platform>[a-z0-9+ ._-]+)\s*$",
    re.IGNORECASE,
)


def _load_local_key() -> tuple[str, str]:
    base = Path(__file__).resolve().parent
    for name in CONFIG_NAMES:
        path = base / name
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        key = str(data.get("GEMINI_API_KEY", "")).strip()
        if key:
            return key, path.name
    return "", ""


def _get_client() -> tuple[Any | None, str, str]:
    if genai is None:
        return None, "local", "google-genai is not installed. Assistant will use local fallback mode."

    key = os.getenv("GEMINI_API_KEY", "").strip()
    source = "environment"
    if not key:
        key, source = _load_local_key()
    if not key:
        return None, "local", "GEMINI_API_KEY is not configured. Assistant will use local fallback mode."

    try:
        return genai.Client(api_key=key), "gemini", f"Gemini ready via {source}."
    except Exception as exc:
        return None, "local", f"Gemini initialization failed: {exc}"


def assistant_status() -> dict[str, Any]:
    _client, provider, message = _get_client()
    return {
        "available": provider == "gemini",
        "provider": provider,
        "message": message,
        "model": MODEL if provider == "gemini" else "local-fallback",
    }


def extract_error_text_from_image(image_bytes: bytes, mime_type: str, context: str = "") -> str:
    client, provider, message = _get_client()
    if provider != "gemini" or client is None or genai_types is None:
        raise RuntimeError(message or "Gemini image analysis is not available.")

    prompt = (
        "You are reading a Windows troubleshooting screenshot.\n"
        "Extract the exact visible error text, warning text, or setup/problem text from this image.\n"
        "If multiple lines are relevant, return the most important text first and keep it concise.\n"
        "Do not add markdown, bullets, or explanation. Return plain text only.\n"
    )
    if context.strip():
        prompt += f"User context: {context.strip()}\n"

    try:
        response = client.models.generate_content(
            model=MODEL,
            contents=[
                prompt,
                genai_types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            ],
        )
    except Exception as exc:
        if genai_errors is not None and isinstance(exc, genai_errors.ClientError):
            raise RuntimeError(f"Gemini could not read this screenshot: {exc}") from exc
        raise RuntimeError(f"Screenshot analysis failed: {exc}") from exc

    extracted = (response.text or "").strip()
    if not extracted:
        raise RuntimeError("No readable issue text was extracted from the image.")
    return extracted


def _extract_json(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        parts = cleaned.split("```")
        for part in parts:
            part = part.strip()
            if part.startswith("json"):
                return part[4:].strip()
            if part.startswith("{"):
                return part
    return cleaned


def _score_map(issue_signature: str) -> dict[str, dict[str, Any]]:
    remembered = {}
    for row in top_actions(issue_signature, limit=8):
        action_id = row["action"].get("id") if isinstance(row.get("action"), dict) else None
        remembered[action_id or row["action_id"]] = row
    return remembered


def _rank_actions(issue_signature: str, action_specs: list[Any]) -> list[dict[str, Any]]:
    remembered = _score_map(issue_signature)
    actions: list[dict[str, Any]] = []
    seen: set[str] = set()

    for spec in action_specs:
        if isinstance(spec, str):
            action = public_action(spec)
        elif isinstance(spec, dict):
            action_id = str(spec.get("id", "")).strip()
            action = public_action(action_id, spec.get("params", {})) if action_id else None
        else:
            action = None

        if not action:
            continue

        dedupe_key = json.dumps({"id": action["id"], "params": action.get("params", {})}, ensure_ascii=True, sort_keys=True)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        memory = remembered.get(action["id"], {})
        action["score"] = memory.get("score", 0.5)
        action["success_count"] = memory.get("success_count", 0)
        action["failure_count"] = memory.get("failure_count", 0)
        actions.append(action)

    actions.sort(key=lambda item: (-float(item.get("score", 0.5)), item.get("requires_admin", False), item["label"].lower()))
    return actions


def _default_actions_for_signature(issue_signature: str) -> list[Any]:
    if issue_signature in {"assistant_overview", "general_support"}:
        return []

    profile = get_issue_profile(issue_signature)
    action_specs: list[Any] = list(profile.get("action_ids", []))
    remembered = top_actions(issue_signature, limit=4)
    for row in remembered:
        action = row.get("action")
        if isinstance(action, dict):
            action_specs.insert(0, {"id": action.get("id"), "params": action.get("params", {})})
    return action_specs


def _system_snapshot(*, allow_refresh: bool = True) -> dict[str, Any] | None:
    global _SYSTEM_SNAPSHOT_CACHE, _SYSTEM_SNAPSHOT_CACHE_AT

    now = time.monotonic()
    if _SYSTEM_SNAPSHOT_CACHE is not None and now - _SYSTEM_SNAPSHOT_CACHE_AT < SYSTEM_SNAPSHOT_TTL_SECONDS:
        return dict(_SYSTEM_SNAPSHOT_CACHE)
    if not allow_refresh:
        return dict(_SYSTEM_SNAPSHOT_CACHE) if _SYSTEM_SNAPSHOT_CACHE is not None else None

    info = build_system_info(0)
    missing_runtime = [item["name"] for item in info.get("runtime", []) if item.get("status") == "missing"]
    snapshot = {
        "os": info.get("os", {}).get("name", "Windows"),
        "cpu_percent": info.get("cpu", {}).get("usage_percent", 0),
        "memory_percent": info.get("memory", {}).get("percent", 0),
        "missing_runtime": missing_runtime[:4],
    }
    _SYSTEM_SNAPSHOT_CACHE = snapshot
    _SYSTEM_SNAPSHOT_CACHE_AT = now
    return dict(snapshot)


def _seed_actions(issue_signature: str, actions: list[dict[str, Any]]) -> None:
    for action in actions:
        seed_action(issue_signature, action)


def _should_auto_run(result: dict[str, Any]) -> bool:
    actions = result.get("actions", [])
    if result.get("issue_signature") != "desktop_controls":
        return False
    if len(actions) != 1:
        return False

    action = actions[0]
    return (
        action.get("kind") in AUTO_RUN_KINDS
        and action.get("risk") in AUTO_RUN_RISKS
        and not action.get("requires_admin", False)
    )


def _is_simple_greeting(message: str) -> bool:
    return bool(GREETING_PATTERN.match((message or "").strip()))


def _greeting_response() -> dict[str, Any]:
    return {
        "response": (
            "Hello! I am Ctrl + You, your AI-based troubleshooter and desktop assistant. "
            "Tell me the Windows issue, setup task, or media task you want help with."
        ),
        "issue_signature": "assistant_overview",
        "actions": [],
        "manual_steps": [
            "Examples: 'camera not working', 'set volume to 50%', 'mss32.dll missing in gta', or 'play Chanel on Apple Music'."
        ],
        "provider": "local-direct",
        "auto_run": False,
    }


def _media_play_response(message: str) -> dict[str, Any] | None:
    match = MEDIA_PLAY_PATTERN.search((message or "").strip())
    if not match:
        return None

    query = match.group("query").strip(" .!?\"'")
    platform_input = match.group("platform").strip()
    platform = normalize_media_platform(platform_input)
    if not platform or not query:
        return None

    action = public_action("media.open_platform_search", {"platform": platform, "query": query})
    assert action is not None
    platform_label = action["label"].replace("Play on ", "")
    if platform == "youtube":
        response = (
            f"I can open the top YouTube match for '{query}' and ask the browser to autoplay it."
        )
        manual_steps = [
            "This opens a concrete YouTube watch link instead of the generic search page.",
            "Autoplay still depends on your browser policy and YouTube restrictions.",
        ]
    elif platform == "spotify":
        response = (
            f"I can send '{query}' straight to the installed Spotify app instead of opening Edge."
        )
        manual_steps = [
            "This targets the Spotify app on this PC.",
            "Spotify decides whether it lands on search results or starts playback based on the signed-in app session.",
        ]
    elif platform == "apple_music":
        response = (
            f"I can open Apple Music on the closest matching track I find for '{query}'."
        )
        manual_steps = [
            "This targets the Apple Music app handler instead of a generic browser search.",
            "Actual playback still depends on Apple Music sign-in and catalog availability.",
        ]
    else:
        response = (
            f"I can open {platform_label} with results for '{query}'. "
            "If you are already signed in there, you can start playback from that page."
        )
        manual_steps = [
            "This opens the platform search page in your default browser.",
            "Some services still need one extra click before audio or video starts.",
        ]
    return {
        "response": response,
        "issue_signature": "desktop_controls",
        "actions": [action],
        "manual_steps": manual_steps,
        "provider": "local-direct",
        "auto_run": False,
    }


def _extract_open_request_target(message: str) -> str | None:
    match = OPEN_REQUEST_PATTERN.match((message or "").strip())
    if not match:
        return None

    target = match.group("target").strip(" .!?\"'")
    target = re.sub(r"\b(?:please|for me)\b\s*$", "", target, flags=re.IGNORECASE).strip()
    target = re.sub(r"^(?:the|my)\s+", "", target, flags=re.IGNORECASE).strip()
    return target or None


def _direct_desktop_response(message: str) -> dict[str, Any] | None:
    normalized = (message or "").strip().lower()
    if not normalized:
        return None

    if _is_simple_greeting(message):
        return _greeting_response()

    media = _media_play_response(message)
    if media is not None:
        return media

    open_target = _extract_open_request_target(message)
    if open_target:
        app = normalize_known_app_name(open_target)
        if app:
            action = public_action("app.open_known", {"app": app})
            assert action is not None
            return {
                "response": f"I can open {action['label'].replace('Open ', '')} for you right away. Approve the action below if you want to launch it.",
                "issue_signature": "desktop_controls",
                "actions": [action],
                "manual_steps": [],
                "provider": "local-direct",
                "auto_run": False,
            }

    volume_match = VOLUME_PATTERN.search(normalized)
    if volume_match:
        percent = max(0, min(100, int(volume_match.group(1))))
        action = public_action("audio.set_volume", {"percent": percent})
        assert action is not None
        return {
            "response": f"I can change the system volume to {percent}% for you. Review the action below and approve it if that is the level you want.",
            "issue_signature": "desktop_controls",
            "actions": [action],
            "manual_steps": ["If you want a different level after it runs, tell me the new percentage."],
            "provider": "local-direct",
            "auto_run": False,
        }

    brightness_match = BRIGHTNESS_PATTERN.search(normalized)
    if brightness_match:
        percent = max(0, min(100, int(brightness_match.group(1))))
        action = public_action("display.set_brightness", {"percent": percent})
        assert action is not None
        return {
            "response": f"I can set the display brightness to {percent}% on supported Windows devices. Approve the action below if you want me to do it now.",
            "issue_signature": "desktop_controls",
            "actions": [action],
            "manual_steps": ["Some external monitors do not expose software brightness controls to Windows."],
            "provider": "local-direct",
            "auto_run": False,
        }

    if any(token in normalized for token in ("mute", "unmute")) and "microphone" not in normalized:
        muted = "unmute" not in normalized
        action = public_action("audio.toggle_mute", {"muted": muted})
        assert action is not None
        return {
            "response": "I can change the speaker mute state locally. Review the action below and approve it if this is what you want.",
            "issue_signature": "desktop_controls",
            "actions": [action],
            "manual_steps": [],
            "provider": "local-direct",
            "auto_run": False,
        }

    if CAMERA_PATTERN.search(normalized) and (ACCESS_PATTERN.search(normalized) or any(phrase in normalized for phrase in (
        "camera not working",
        "camera is not working",
        "camera isn't working",
        "cannot access camera",
        "can't access camera",
        "camera blocked",
    ))):
        actions = _rank_actions(
            "camera_microphone",
            [
                "privacy.enable_camera_access",
                "driver.scan_devices",
                "driver.start_windows_update_scan",
                "driver.install_windows_updates",
                "config.open_device_manager",
            ],
        )
        return {
            "response": "I can start with the common Windows fixes for a blocked camera: enable camera privacy access, rescan devices, and then trigger Windows Update driver checks. Approve the action you want to run first.",
            "issue_signature": "camera_microphone",
            "actions": actions,
            "manual_steps": [
                "If the camera still stays blocked after privacy is enabled, run the device scan next.",
                "If Windows finds a better driver, approve the update install action after the scan.",
            ],
            "provider": "local-direct",
            "auto_run": False,
        }

    if MICROPHONE_PATTERN.search(normalized) and ACCESS_PATTERN.search(normalized):
        actions = _rank_actions(
            "camera_microphone",
            [
                "privacy.enable_microphone_access",
                "driver.scan_devices",
                "driver.start_windows_update_scan",
                "config.open_device_manager",
            ],
        )
        return {
            "response": "I can turn microphone access back on and then help Windows re-check the device state. Approve the action you want to run first.",
            "issue_signature": "camera_microphone",
            "actions": actions,
            "manual_steps": ["If the mic still fails, run the device scan or open Device Manager next."],
            "provider": "local-direct",
            "auto_run": False,
        }

    if DRIVER_PATTERN.search(normalized) and any(word in normalized for word in ("update", "install", "reinstall", "scan", "fix")):
        actions = _rank_actions(
            "driver_device",
            [
                "driver.scan_devices",
                "driver.start_windows_update_scan",
                "driver.install_windows_updates",
                "config.open_device_manager",
                "config.open_windows_update",
            ],
        )
        return {
            "response": "I can start the safer automated driver-recovery flow here: rescan devices, ask Windows Update to check for drivers, and then install any available update packages you approve.",
            "issue_signature": "driver_device",
            "actions": actions,
            "manual_steps": [
                "Use the scan first for missing or recently connected devices.",
                "Use the install action only after you are ready for Windows Update to apply packages.",
            ],
            "provider": "local-direct",
            "auto_run": False,
        }

    return None


def _local_response(issue_signature: str) -> dict[str, Any]:
    profile = get_issue_profile(issue_signature)
    actions = _rank_actions(issue_signature, _default_actions_for_signature(issue_signature))
    _seed_actions(issue_signature, actions)

    if issue_signature == "assistant_overview":
        response = "I am your AI-based troubleshooter and desktop assistant. Tell me what you want to fix, change, open, or play."
        manual_steps = [
            "Examples: 'wifi connected but no internet', 'camera blocked by privacy', 'set brightness to 40%', or 'play Numb on Spotify'."
        ]
    elif issue_signature == "general_support":
        response = "I need a little more detail before I suggest an action. Tell me the exact error, the app/game name, or the desktop task you want."
        manual_steps = [
            profile["fix"],
            "You can also use prompts like 'open notepad', 'set volume to 50%', or 'play Interstellar on Prime Video'.",
        ]
    else:
        response = (
            f"I am your AI-based troubleshooter. Based on what you shared, this looks closest to '{profile['language']}'. "
            "Review the suggested safe actions below and only run the one that matches what you want to change."
        )
        manual_steps = [profile["fix"], "If the first safe action does not help, tell me exactly what changed or copy the full error text."]

    return {
        "response": response,
        "issue_signature": issue_signature,
        "actions": actions,
        "manual_steps": manual_steps,
        "provider": "local",
        "auto_run": False,
    }


def _gemini_response(message: str, issue_signature: str, context: str) -> dict[str, Any] | None:
    client, provider, _message = _get_client()
    if provider != "gemini" or client is None:
        return None

    snapshot = _system_snapshot()
    remembered = top_actions(issue_signature, limit=5)
    remembered_summary = [
        {
            "action_id": row["action"].get("id", row["action_id"]),
            "params": row["action"].get("params", {}),
            "score": row["score"],
            "success_count": row["success_count"],
            "failure_count": row["failure_count"],
        }
        for row in remembered
    ]

    prompt = (
        "You are Ctrl + You, a Windows desktop troubleshooter.\n"
        "Speak like a calm support assistant. Start from the attitude: 'I am AI Based trouble shooter, how can I help you today?' but adapt it to the user's request.\n"
        "Only recommend actions from the approved action registry below. Never invent commands, keyboard control, mouse control, or registry edits.\n"
        "You may return parameterized actions for volume, brightness, mute, or approved app launch tasks.\n"
        "Return strict JSON only. No markdown.\n"
        "Schema: {\"response\": string, \"issue_signature\": string, \"actions\": [{\"id\": string, \"params\": object}], \"manual_steps\": [string]}\n"
        f"Detected issue signature: {issue_signature}\n"
        f"User context: {context or 'none'}\n"
        f"System snapshot: {json.dumps(snapshot, ensure_ascii=True)}\n"
        f"Remembered successful actions: {json.dumps(remembered_summary, ensure_ascii=True)}\n"
        "Approved action registry:\n"
        f"{catalog_for_prompt()}\n"
        f"User message: {message}"
    )

    try:
        response = client.models.generate_content(model=MODEL, contents=prompt)
        raw_text = (response.text or "").strip()
        payload = json.loads(_extract_json(raw_text))
    except json.JSONDecodeError:
        return None
    except Exception as exc:
        if genai_errors is not None and isinstance(exc, genai_errors.ClientError):
            return None
        return None

    response_text = str(payload.get("response", "")).strip()
    suggested_signature = str(payload.get("issue_signature", issue_signature)).strip() or issue_signature
    if suggested_signature not in ISSUE_PROFILES:
        suggested_signature = issue_signature

    raw_actions = payload.get("actions", [])
    if not isinstance(raw_actions, list):
        raw_actions = []

    action_specs: list[Any] = []
    for item in raw_actions:
        if isinstance(item, str):
            action_specs.append(item)
        elif isinstance(item, dict):
            action_id = str(item.get("id", "")).strip()
            if action_id:
                action_specs.append({"id": action_id, "params": item.get("params", {})})

    manual_steps = [step for step in payload.get("manual_steps", []) if isinstance(step, str)]
    if suggested_signature in {"assistant_overview", "general_support"}:
        action_specs = []
    ranked = _rank_actions(suggested_signature, action_specs or _default_actions_for_signature(suggested_signature))
    _seed_actions(suggested_signature, ranked)

    return {
        "response": response_text or "I reviewed the request and picked the safest actions I can offer on this PC.",
        "issue_signature": suggested_signature,
        "actions": ranked,
        "manual_steps": manual_steps[:4],
        "provider": "gemini",
        "auto_run": False,
    }


def chat_reply(message: str, context: str = "") -> dict[str, Any]:
    direct = _direct_desktop_response(message)
    if direct is not None:
        _seed_actions(direct["issue_signature"], direct["actions"])
        direct["auto_run"] = _should_auto_run(direct)
        direct["system_summary"] = _system_snapshot(allow_refresh=False)
        return direct

    combined = " ".join(part for part in [message, context] if part).strip()
    issue_signature = detect_issue_signature(combined)

    result = _gemini_response(message, issue_signature, context)
    if result is None:
        result = _local_response(issue_signature)

    result["auto_run"] = _should_auto_run(result)
    result["system_summary"] = _system_snapshot()
    return result

