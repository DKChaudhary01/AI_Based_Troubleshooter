from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from runtime_paths import runtime_data_dir

SELF_IMPROVEMENTS_PATH = runtime_data_dir() / "self_improvements.json"
SUPPORTED_IMPROVEMENT_STATUSES = {"planned", "active", "done", "dismissed"}
SUPPORTED_IMPROVEMENT_PRIORITIES = {"low", "medium", "high"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _normalize_lookup_text(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = re.sub(r"[^a-z0-9+]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _slugify(value: str, fallback: str = "improvement") -> str:
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return text[:56] or fallback


def _load_payload() -> dict[str, Any]:
    if not SELF_IMPROVEMENTS_PATH.exists():
        return {"items": []}
    try:
        payload = json.loads(SELF_IMPROVEMENTS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"items": []}
    items = payload.get("items")
    if not isinstance(items, list):
        return {"items": []}
    return {"items": [item for item in items if isinstance(item, dict)]}


def _save_payload(payload: dict[str, Any]) -> None:
    SELF_IMPROVEMENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SELF_IMPROVEMENTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _normalize_tags(tags: Any) -> list[str]:
    if not isinstance(tags, list):
        return []
    normalized: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        lookup = _normalize_lookup_text(tag)
        if not lookup or lookup in seen:
            continue
        seen.add(lookup)
        normalized.append(lookup)
    return normalized[:12]


def list_self_improvements(status: str = "", limit: int = 100) -> list[dict[str, Any]]:
    items = [dict(item) for item in _load_payload().get("items", [])]
    normalized_status = str(status or "").strip().lower()
    if normalized_status:
        items = [item for item in items if str(item.get("status") or "").strip().lower() == normalized_status]
    items.sort(key=lambda item: str(item.get("updated_at") or item.get("created_at") or ""), reverse=True)
    return items[: max(1, min(int(limit or 100), 500))]


def get_self_improvement(item_id: str) -> dict[str, Any] | None:
    lookup = str(item_id or "").strip().lower()
    if not lookup:
        return None
    for item in list_self_improvements(limit=500):
        if str(item.get("id") or "").strip().lower() == lookup:
            return dict(item)
    return None


def _match_score(item: dict[str, Any], query: str) -> tuple[int, int]:
    normalized_query = _normalize_lookup_text(query)
    if not normalized_query:
        return (-1, -1)

    title = _normalize_lookup_text(item.get("title", ""))
    item_id = _normalize_lookup_text(str(item.get("id") or "").replace("improvement.", ""))
    summary = _normalize_lookup_text(item.get("summary", ""))
    tags = [_normalize_lookup_text(tag) for tag in item.get("tags", []) if str(tag).strip()]
    candidates = [title, item_id, summary, *tags]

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


def resolve_self_improvement(query: str) -> dict[str, Any] | None:
    best_item: dict[str, Any] | None = None
    best_score = (-1, -1)
    for item in list_self_improvements(limit=500):
        score = _match_score(item, query)
        if score > best_score:
            best_score = score
            best_item = item
    return dict(best_item) if best_item and best_score[0] >= 0 else None


def save_self_improvement(item: dict[str, Any]) -> dict[str, Any]:
    title = str(item.get("title") or "").strip()
    if not title:
        raise ValueError("Improvement title is required.")

    summary = str(item.get("summary") or "").strip()
    if not summary:
        summary = f"Improve the assistant around: {title}."

    item_id = str(item.get("id") or "").strip().lower()
    if item_id and not item_id.startswith("improvement."):
        item_id = f"improvement.{_slugify(item_id)}"
    if not item_id:
        item_id = f"improvement.{_slugify(title)}"

    existing = get_self_improvement(item_id)
    if existing is None and item.get("query"):
        existing = resolve_self_improvement(str(item.get("query") or ""))
        if existing:
            item_id = str(existing.get("id") or item_id)

    status = str(item.get("status") or (existing or {}).get("status") or "planned").strip().lower()
    if status not in SUPPORTED_IMPROVEMENT_STATUSES:
        status = "planned"

    priority = str(item.get("priority") or (existing or {}).get("priority") or "medium").strip().lower()
    if priority not in SUPPORTED_IMPROVEMENT_PRIORITIES:
        priority = "medium"

    suggested_changes = item.get("suggested_changes")
    if not isinstance(suggested_changes, list):
        suggested_changes = (existing or {}).get("suggested_changes", [])
    clean_changes: list[str] = []
    seen_changes: set[str] = set()
    for change in suggested_changes or []:
        text = str(change or "").strip()
        key = text.lower()
        if not text or key in seen_changes:
            continue
        seen_changes.add(key)
        clean_changes.append(text)

    feedback_count = int(item.get("feedback_count") or (existing or {}).get("feedback_count") or 0)
    increment_feedback = int(item.get("feedback_increment") or 0)
    if increment_feedback > 0:
        feedback_count += increment_feedback

    now = _utc_now()
    normalized = {
        "id": item_id,
        "title": title,
        "summary": summary,
        "status": status,
        "priority": priority,
        "source": str(item.get("source") or (existing or {}).get("source") or "manual").strip() or "manual",
        "tags": _normalize_tags(item.get("tags") if "tags" in item else (existing or {}).get("tags", [])),
        "suggested_changes": clean_changes[:10],
        "feedback_count": feedback_count,
        "last_feedback_at": str(item.get("last_feedback_at") or (existing or {}).get("last_feedback_at") or "").strip(),
        "created_at": str((existing or {}).get("created_at") or item.get("created_at") or now),
        "updated_at": now,
    }

    payload = _load_payload()
    items = [
        candidate
        for candidate in payload.get("items", [])
        if str(candidate.get("id") or "").strip().lower() != item_id
    ]
    items.insert(0, normalized)
    payload["items"] = items[:300]
    _save_payload(payload)
    return dict(normalized)


def delete_self_improvement(query: str) -> dict[str, Any]:
    target = resolve_self_improvement(query)
    if target is None:
        raise ValueError("No matching self-improvement item was found.")
    item_id = str(target.get("id") or "").strip().lower()
    payload = _load_payload()
    payload["items"] = [
        item
        for item in payload.get("items", [])
        if str(item.get("id") or "").strip().lower() != item_id
    ]
    _save_payload(payload)
    return target


def update_self_improvement_status(query: str, status: str) -> dict[str, Any]:
    normalized_status = str(status or "").strip().lower()
    if normalized_status not in SUPPORTED_IMPROVEMENT_STATUSES:
        raise ValueError("Status must be planned, active, done, or dismissed.")
    target = resolve_self_improvement(query)
    if target is None:
        raise ValueError("No matching self-improvement item was found.")
    target["status"] = normalized_status
    return save_self_improvement(target)
