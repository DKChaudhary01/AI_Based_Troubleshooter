from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from runtime_paths import runtime_data_dir

CUSTOM_TOOLS_PATH = runtime_data_dir() / "custom_tools.json"
SUPPORTED_CUSTOM_TOOL_KINDS = {"cmd", "powershell", "uri", "url"}
SUPPORTED_CUSTOM_TOOL_RISKS = {"none", "low", "medium", "high"}


def _normalize_lookup_text(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = re.sub(r"[^a-z0-9+]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _slugify(value: str, fallback: str = "tool") -> str:
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return text[:48] or fallback


def _load_payload() -> dict[str, Any]:
    if not CUSTOM_TOOLS_PATH.exists():
        return {"tools": []}
    try:
        payload = json.loads(CUSTOM_TOOLS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"tools": []}
    tools = payload.get("tools")
    if not isinstance(tools, list):
        return {"tools": []}
    return {"tools": [tool for tool in tools if isinstance(tool, dict)]}


def _save_payload(payload: dict[str, Any]) -> None:
    CUSTOM_TOOLS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_TOOLS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _normalize_aliases(label: str, aliases: list[str]) -> list[str]:
    candidates = [label, *aliases]
    seen: set[str] = set()
    normalized: list[str] = []
    for candidate in candidates:
        lookup = _normalize_lookup_text(candidate)
        if not lookup or lookup in seen:
            continue
        seen.add(lookup)
        normalized.append(lookup)
    return normalized[:12]


def list_custom_tools() -> list[dict[str, Any]]:
    tools = _load_payload().get("tools", [])
    return [dict(tool) for tool in tools]


def get_custom_tool(action_id: str) -> dict[str, Any] | None:
    lookup = str(action_id or "").strip().lower()
    if not lookup:
        return None
    for tool in list_custom_tools():
        if str(tool.get("id") or "").strip().lower() == lookup:
            return dict(tool)
    return None


def save_custom_tool(tool: dict[str, Any]) -> dict[str, Any]:
    label = str(tool.get("label") or "").strip()
    if not label:
        raise ValueError("Tool label is required.")

    kind = str(tool.get("kind") or "").strip().lower()
    if kind not in SUPPORTED_CUSTOM_TOOL_KINDS:
        raise ValueError("Tool kind must be cmd, powershell, uri, or url.")

    requires_admin = bool(tool.get("requires_admin"))
    risk = str(tool.get("risk") or "low").strip().lower()
    if risk not in SUPPORTED_CUSTOM_TOOL_RISKS:
        risk = "low"

    action_id = str(tool.get("id") or "").strip().lower()
    if action_id and not action_id.startswith("custom."):
        action_id = f"custom.{_slugify(action_id)}"
    if not action_id:
        action_id = f"custom.{_slugify(label)}"

    summary = str(tool.get("summary") or "").strip() or f"Run the custom tool {label}."
    aliases = tool.get("aliases") if isinstance(tool.get("aliases"), list) else []
    alias_list = [str(alias).strip() for alias in aliases if str(alias).strip()]
    normalized_aliases = _normalize_aliases(label, alias_list)

    normalized: dict[str, Any] = {
        "id": action_id,
        "label": label,
        "summary": summary,
        "kind": kind,
        "requires_admin": requires_admin,
        "risk": risk,
        "aliases": normalized_aliases,
        "parameter_fields": [],
        "is_custom_tool": True,
    }

    if kind == "cmd":
        command = tool.get("command")
        if not isinstance(command, list) or not command or not all(str(part).strip() for part in command):
            raise ValueError("Command tools need a non-empty command array.")
        normalized["command"] = [str(part) for part in command]
    elif kind == "powershell":
        script = str(tool.get("script") or "").strip()
        if not script:
            raise ValueError("PowerShell tools need a script.")
        normalized["script"] = script
    else:
        target = str(tool.get("target") or "").strip()
        if not target:
            raise ValueError("URI and URL tools need a target.")
        normalized["target"] = target

    payload = _load_payload()
    tools = [existing for existing in payload.get("tools", []) if str(existing.get("id") or "").strip().lower() != action_id]
    tools.insert(0, normalized)
    payload["tools"] = tools[:200]
    _save_payload(payload)
    return dict(normalized)


def _match_score(tool: dict[str, Any], query: str) -> tuple[int, int]:
    normalized_query = _normalize_lookup_text(query)
    if not normalized_query:
        return (-1, -1)

    aliases = [str(alias) for alias in tool.get("aliases", []) if str(alias).strip()]
    label = _normalize_lookup_text(tool.get("label", ""))
    action_id = _normalize_lookup_text(str(tool.get("id") or "").replace("custom.", ""))
    candidates = [label, action_id, *aliases]
    best = (-1, -1)
    for candidate in candidates:
        if not candidate:
            continue
        if normalized_query == candidate:
            score = (3, len(candidate))
        elif normalized_query in candidate or candidate in normalized_query:
            score = (2, len(candidate))
        else:
            score = (-1, -1)
        if score > best:
            best = score
    return best


def resolve_custom_tool(query: str) -> dict[str, Any] | None:
    best_tool: dict[str, Any] | None = None
    best_score = (-1, -1)
    for tool in list_custom_tools():
        score = _match_score(tool, query)
        if score > best_score:
            best_score = score
            best_tool = tool
    return dict(best_tool) if best_tool and best_score[0] >= 0 else None


def delete_custom_tool(query: str) -> dict[str, Any]:
    target = resolve_custom_tool(query)
    if target is None:
        raise ValueError("No matching custom tool was found.")
    action_id = str(target.get("id") or "").strip().lower()
    payload = _load_payload()
    payload["tools"] = [
        tool
        for tool in payload.get("tools", [])
        if str(tool.get("id") or "").strip().lower() != action_id
    ]
    _save_payload(payload)
    return target


def match_custom_tool_from_text(message: str) -> dict[str, Any] | None:
    normalized_message = _normalize_lookup_text(message)
    if not normalized_message:
        return None

    verbs = ("open ", "run ", "start ", "launch ", "use ", "execute ")
    for tool in list_custom_tools():
        aliases = [str(alias) for alias in tool.get("aliases", []) if str(alias).strip()]
        if not aliases:
            aliases = [_normalize_lookup_text(tool.get("label", ""))]
        for alias in aliases:
            if not alias:
                continue
            if normalized_message == alias:
                return dict(tool)
            if any(normalized_message == f"{verb}{alias}" for verb in verbs):
                return dict(tool)
    return None


def custom_tool_prompt_rows() -> list[str]:
    rows: list[str] = []
    for tool in list_custom_tools():
        rows.append(
            f"- {tool['id']}: {tool['label']} | risk={tool.get('risk', 'low')} | admin={str(bool(tool.get('requires_admin'))).lower()} | {tool.get('summary', '')}"
        )
    return rows
