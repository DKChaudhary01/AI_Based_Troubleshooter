from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from actions import public_action
from issue_profiles import detect_issue_signature, get_issue_profile
from rules import analyze_error_text
from store import fetch_analysis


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


def build_fix_steps(analysis: dict[str, Any]) -> tuple[list[dict[str, Any]], float]:
    signature = detect_issue_signature(analysis.get("error_message", ""))
    profile = get_issue_profile(signature)
    action_ids = profile.get("action_ids", [])

    steps: list[dict[str, Any]] = [
        {
            "id": 1,
            "label": "Capture the current error state",
            "desc": "Keep the exact message, screenshot, or installer state visible before changing anything.",
            "risk": "none",
            "seconds": 0.3,
        },
        {
            "id": 2,
            "label": "Confirm the likely root cause",
            "desc": profile["explanation"],
            "risk": "none",
            "seconds": 0.5,
        },
    ]

    next_step_id = 3
    for action_id in action_ids[:3]:
        action = public_action(action_id)
        if not action:
            continue
        steps.append(
            {
                "id": next_step_id,
                "label": action["label"],
                "desc": f"{action['summary']} This action is permission-gated inside the assistant.",
                "risk": action["risk"],
                "seconds": 0.7 if action["requires_admin"] else 0.4,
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
            }
        )

    public_steps = [
        {
            "id": step["id"],
            "label": step["label"],
            "desc": step["desc"],
            "risk": step["risk"],
            "duration": f"~{step['seconds']:.1f}s",
        }
        for step in steps
    ]
    total_duration = round(sum(step["seconds"] for step in steps), 2)
    return public_steps, total_duration
