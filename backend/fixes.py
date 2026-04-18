from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException

from actions import public_action
from issue_profiles import detect_issue_signature, get_issue_profile
from rules import analyze_error_text
from store import fetch_analysis

SAFE_AUTO_RUN_RISKS = {"none", "low"}
SAFE_AUTO_RUN_KINDS = {"cmd", "uri", "url", "powershell", "local", "media"}
ENTRY_POINT_MISMATCH_PATTERN = re.compile(r"\b(entry point|dynamic link library|mss32|miles sound)\b", re.IGNORECASE)


def resolve_fix_context(analysis_id: int | None, error_message: str = "", language: str = "", severity: str = "") -> dict[str, Any]:
    if analysis_id:
        analysis = fetch_analysis(analysis_id)
        if analysis is None:
            raise HTTPException(status_code=404, detail="analysis not found")
        return analysis

    if error_message.strip():
        analysis = analyze_error_text(error_message, language)
        return {
            "id": None,
            "timestamp": "",
            "error_message": error_message,
            "language": analysis["language"],
            "severity": severity or analysis["severity"],
            "explanation": analysis["explanation"],
            "fix": analysis["fix"],
            "causes": analysis["causes"],
            "confidence": analysis["confidence"],
            "resources": analysis.get("resources", []),
        }

    raise HTTPException(status_code=422, detail="analysis_id or error_message is required")


def _analysis_text(analysis: dict[str, Any]) -> str:
    return "\n".join(
        str(part).strip()
        for part in (
            analysis.get("error_message", ""),
            analysis.get("explanation", ""),
            analysis.get("fix", ""),
        )
        if str(part).strip()
    )


def _looks_like_entry_point_mismatch(analysis: dict[str, Any]) -> bool:
    return bool(ENTRY_POINT_MISMATCH_PATTERN.search(_analysis_text(analysis)))


def _is_safe_auto_action(action: dict[str, Any]) -> bool:
    return (
        bool(action)
        and not action.get("requires_admin")
        and str(action.get("risk") or "").lower() in SAFE_AUTO_RUN_RISKS
        and str(action.get("kind") or "").lower() in SAFE_AUTO_RUN_KINDS
    )


def _extract_fix_guidance(analysis: dict[str, Any], limit: int = 2) -> list[str]:
    seen: set[str] = set()
    items: list[str] = []

    for raw_line in str(analysis.get("fix") or "").splitlines():
        line = re.sub(r"^\s*\d+[.)]?\s*", "", raw_line).strip(" \t-")
        if not line:
            continue
        normalized = line.lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        items.append(line)
        if len(items) >= limit:
            break

    return items


def _append_action_step(
    steps: list[dict[str, Any]],
    *,
    step_id: int,
    label: str,
    desc: str,
    risk: str,
    seconds: float,
    action_id: str,
    params: dict[str, Any] | None = None,
    auto_run: bool = False,
) -> None:
    action = public_action(action_id, params or {})
    if action is None:
        return

    steps.append(
        {
            "id": step_id,
            "label": label,
            "desc": desc,
            "risk": risk,
            "seconds": seconds,
            "kind": "action",
            "action_id": action_id,
            "params": action.get("params", {}),
            "action": action,
            "auto_run": auto_run,
            "status": "pending",
            "output": "",
        }
    )


def build_fix_steps(analysis: dict[str, Any]) -> tuple[str, list[dict[str, Any]], float]:
    signature = detect_issue_signature(analysis.get("error_message", ""))
    profile = get_issue_profile(signature)
    action_ids = list(profile.get("action_ids", []))
    looks_like_entry_point_mismatch = _looks_like_entry_point_mismatch(analysis)
    if looks_like_entry_point_mismatch:
        action_ids = []

    steps: list[dict[str, Any]] = [
        {
            "id": 1,
            "label": "Review the diagnosis",
            "desc": analysis.get("explanation") or profile["explanation"],
            "risk": "none",
            "seconds": 0.3,
            "kind": "info",
            "action_id": None,
            "params": {},
            "action": None,
            "auto_run": False,
            "status": "completed",
            "output": "",
        },
    ]

    next_step_id = 2
    auto_action_reserved = False

    for resource in analysis.get("resources", []):
        url = str(resource.get("url") or "").strip()
        label = str(resource.get("label") or "Open resource").strip()
        kind = str(resource.get("kind") or "reference").strip().lower()
        if not url:
            continue

        params = {
            "url": url,
            "label": label,
            "summary": f"Open this {kind} resource for the current fix.",
        }
        action = public_action("web.open_url", params)
        if action is None:
            continue

        auto_run = False
        if kind == "official" and not auto_action_reserved and _is_safe_auto_action(action):
            auto_run = True
            auto_action_reserved = True

        _append_action_step(
            steps,
            step_id=next_step_id,
            label=label,
            desc=f"Open a {kind} source that matches this diagnosis.",
            risk=action["risk"],
            seconds=0.45,
            action_id="web.open_url",
            params=params,
            auto_run=auto_run,
        )
        next_step_id += 1

    for action_id in action_ids[:3]:
        action = public_action(action_id)
        if not action:
            continue
        auto_run = False
        if not auto_action_reserved and _is_safe_auto_action(action):
            auto_run = True
            auto_action_reserved = True

        _append_action_step(
            steps,
            step_id=next_step_id,
            label=action["label"],
            desc=action["summary"],
            risk=action["risk"],
            seconds=0.7 if action["requires_admin"] else 0.4,
            action_id=action_id,
            auto_run=auto_run,
        )
        next_step_id += 1

    for guidance_index, guidance in enumerate(_extract_fix_guidance(analysis), start=1):
        steps.append(
            {
                "id": next_step_id,
                "label": f"Recommended step {guidance_index}",
                "desc": guidance,
                "risk": "none",
                "seconds": 0.2,
                "kind": "manual",
                "action_id": None,
                "params": {},
                "action": None,
                "auto_run": False,
                "status": "pending",
                "output": "",
            }
        )
        next_step_id += 1

    steps.append(
        {
            "id": next_step_id,
            "label": "Verify the result",
            "desc": "Retry the install, launch, or setting change and confirm whether the original problem is gone.",
            "risk": "none",
            "seconds": 0.6,
            "kind": "verify",
            "action_id": None,
            "params": {},
            "action": None,
            "auto_run": False,
            "status": "pending",
            "output": "",
        }
    )

    if analysis.get("severity", profile["severity"]).lower() == "critical":
        next_step_id += 1
        steps.append(
            {
                "id": next_step_id,
                "label": "Escalate to deeper Windows repair",
                "desc": "If the first pass fails, return to the assistant and use one of the elevated repair actions or share the exact output.",
                "risk": "medium",
                "seconds": 0.8,
                "kind": "manual",
                "action_id": None,
                "params": {},
                "action": None,
                "auto_run": False,
                "status": "pending",
                "output": "",
            }
        )

    public_steps = [
        {
            "id": step["id"],
            "label": step["label"],
            "desc": step["desc"],
            "risk": step["risk"],
            "duration": f"~{step['seconds']:.1f}s",
            "kind": step.get("kind", "info"),
            "action_id": step.get("action_id"),
            "params": step.get("params", {}),
            "action": step.get("action"),
            "auto_run": bool(step.get("auto_run")),
            "status": step.get("status", "pending"),
            "output": step.get("output", ""),
        }
        for step in steps
    ]
    total_duration = round(sum(step["seconds"] for step in steps), 2)
    return signature, public_steps, total_duration
