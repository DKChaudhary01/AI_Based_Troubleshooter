from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from store import get_connection, utc_now


CREATE_ASSISTANT_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS assistant_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    issue_signature TEXT NOT NULL,
    action_id TEXT NOT NULL,
    action_json TEXT NOT NULL,
    success_count INTEGER NOT NULL DEFAULT 0,
    failure_count INTEGER NOT NULL DEFAULT 0,
    score REAL NOT NULL DEFAULT 0.5,
    last_used TEXT,
    UNIQUE(issue_signature, action_id)
);

CREATE TABLE IF NOT EXISTS assistant_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    issue_signature TEXT NOT NULL,
    action_id TEXT NOT NULL,
    action_json TEXT NOT NULL,
    status TEXT NOT NULL,
    output TEXT NOT NULL,
    as_admin INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS assistant_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    issue_signature TEXT NOT NULL,
    issue_text_norm TEXT NOT NULL,
    response_hash TEXT NOT NULL,
    response_text TEXT NOT NULL,
    action_ids_json TEXT NOT NULL DEFAULT '[]',
    success_count INTEGER NOT NULL DEFAULT 0,
    failure_count INTEGER NOT NULL DEFAULT 0,
    last_used TEXT,
    UNIQUE(issue_signature, issue_text_norm, response_hash)
);
"""

ISSUE_STOPWORDS = {
    "a",
    "an",
    "and",
    "any",
    "be",
    "can",
    "cant",
    "cannot",
    "change",
    "do",
    "error",
    "fix",
    "for",
    "get",
    "give",
    "help",
    "i",
    "im",
    "is",
    "it",
    "its",
    "issue",
    "local",
    "make",
    "me",
    "my",
    "need",
    "on",
    "open",
    "pc",
    "please",
    "problem",
    "run",
    "set",
    "some",
    "that",
    "the",
    "this",
    "to",
    "try",
    "want",
    "with",
    "you",
}


def init_assistant_db() -> None:
    with get_connection() as conn:
        conn.executescript(CREATE_ASSISTANT_TABLES_SQL)
        conn.commit()


def _serialize_action(action: dict[str, Any]) -> str:
    return json.dumps(action, ensure_ascii=True, sort_keys=True)


def _normalize_issue_text(text: str) -> str:
    normalized = re.sub(r"[^a-z0-9\s]+", " ", (text or "").strip().lower())
    tokens = [
        token
        for token in normalized.split()
        if len(token) > 1 and token not in ISSUE_STOPWORDS
    ]
    return " ".join(tokens[:24])


def _response_hash(text: str) -> str:
    payload = (text or "").strip().lower().encode("utf-8", "ignore")
    return hashlib.sha256(payload).hexdigest()


def _token_set(text: str) -> set[str]:
    return {token for token in (text or "").split() if token}


def _similarity(left: str, right: str) -> float:
    left_tokens = _token_set(left)
    right_tokens = _token_set(right)
    if not left_tokens or not right_tokens:
        return 0.0
    intersection = left_tokens & right_tokens
    union = left_tokens | right_tokens
    return len(intersection) / len(union)


def _serialize_action_ids(action_ids: list[str]) -> str:
    cleaned = [str(action_id).strip() for action_id in action_ids if str(action_id).strip()]
    return json.dumps(sorted(set(cleaned)), ensure_ascii=True)


def seed_action(issue_signature: str, action: dict[str, Any]) -> None:
    if not issue_signature or not action.get("id"):
        return
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO assistant_actions (issue_signature, action_id, action_json, score)
            VALUES (?, ?, ?, 0.5)
            """,
            (issue_signature, action["id"], _serialize_action(action)),
        )
        conn.commit()


def top_actions(issue_signature: str, limit: int = 6) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT action_id, action_json, success_count, failure_count, score
            FROM assistant_actions
            WHERE issue_signature = ?
            ORDER BY score DESC, success_count DESC, failure_count ASC
            LIMIT ?
            """,
            (issue_signature, limit),
        ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        results.append(
            {
                "action_id": row["action_id"],
                "action": json.loads(row["action_json"]),
                "success_count": row["success_count"],
                "failure_count": row["failure_count"],
                "score": round(float(row["score"] or 0.5), 2),
            }
        )
    return results


def response_feedback_context(issue_signature: str, issue_text: str, limit: int = 20) -> dict[str, Any]:
    normalized_issue = _normalize_issue_text(issue_text)
    if not normalized_issue:
        return {
            "has_disliked_responses": False,
            "blocked_action_keys": set(),
            "blocked_response_hashes": set(),
            "disliked_count": 0,
        }

    signatures = [issue_signature]
    if issue_signature != "general_support":
        signatures.append("general_support")

    placeholders = ", ".join("?" for _ in signatures)
    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT issue_text_norm, response_hash, response_text, action_ids_json, success_count, failure_count
            FROM assistant_responses
            WHERE issue_signature IN ({placeholders})
            ORDER BY failure_count DESC, success_count ASC, last_used DESC
            LIMIT ?
            """,
            (*signatures, limit),
        ).fetchall()

    blocked_action_keys: set[str] = set()
    blocked_response_hashes: set[str] = set()
    disliked_count = 0

    for row in rows:
        if int(row["failure_count"] or 0) <= int(row["success_count"] or 0):
            continue
        similarity = _similarity(normalized_issue, row["issue_text_norm"])
        if row["issue_text_norm"] != normalized_issue and similarity < 0.45:
            continue
        disliked_count += 1
        blocked_response_hashes.add(str(row["response_hash"]))
        blocked_action_keys.update(json.loads(row["action_ids_json"] or "[]"))

    return {
        "has_disliked_responses": disliked_count > 0,
        "blocked_action_keys": blocked_action_keys,
        "blocked_response_hashes": blocked_response_hashes,
        "disliked_count": disliked_count,
    }


def record_action_run(issue_signature: str, action: dict[str, Any], status: str, output: str, as_admin: bool) -> None:
    if not issue_signature or not action.get("id"):
        return
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO assistant_runs (created_at, issue_signature, action_id, action_json, status, output, as_admin)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                utc_now(),
                issue_signature,
                action["id"],
                _serialize_action(action),
                status,
                output[:2000],
                1 if as_admin else 0,
            ),
        )
        conn.commit()


def feedback_response(
    issue_signature: str,
    issue_text: str,
    response_text: str,
    action_keys: list[str],
    worked: bool,
) -> None:
    if not issue_signature or not response_text:
        return

    normalized_issue = _normalize_issue_text(issue_text) or issue_signature
    response_hash = _response_hash(response_text)

    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO assistant_responses (
                issue_signature,
                issue_text_norm,
                response_hash,
                response_text,
                action_ids_json,
                last_used
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                issue_signature,
                normalized_issue,
                response_hash,
                response_text[:4000],
                _serialize_action_ids(action_keys),
                utc_now(),
            ),
        )

        if worked:
            conn.execute(
                """
                UPDATE assistant_responses
                SET success_count = success_count + 1,
                    response_text = ?,
                    action_ids_json = ?,
                    last_used = ?
                WHERE issue_signature = ? AND issue_text_norm = ? AND response_hash = ?
                """,
                (
                    response_text[:4000],
                    _serialize_action_ids(action_keys),
                    utc_now(),
                    issue_signature,
                    normalized_issue,
                    response_hash,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE assistant_responses
                SET failure_count = failure_count + 1,
                    response_text = ?,
                    action_ids_json = ?,
                    last_used = ?
                WHERE issue_signature = ? AND issue_text_norm = ? AND response_hash = ?
                """,
                (
                    response_text[:4000],
                    _serialize_action_ids(action_keys),
                    utc_now(),
                    issue_signature,
                    normalized_issue,
                    response_hash,
                ),
            )

        conn.commit()


def feedback_action(issue_signature: str, action: dict[str, Any], worked: bool) -> None:
    if not issue_signature or not action.get("id"):
        return

    seed_action(issue_signature, action)

    with get_connection() as conn:
        if worked:
            conn.execute(
                """
                UPDATE assistant_actions
                SET success_count = success_count + 1, last_used = ?, action_json = ?
                WHERE issue_signature = ? AND action_id = ?
                """,
                (utc_now(), _serialize_action(action), issue_signature, action["id"]),
            )
        else:
            conn.execute(
                """
                UPDATE assistant_actions
                SET failure_count = failure_count + 1, last_used = ?, action_json = ?
                WHERE issue_signature = ? AND action_id = ?
                """,
                (utc_now(), _serialize_action(action), issue_signature, action["id"]),
            )

        conn.execute(
            """
            UPDATE assistant_actions
            SET score = CASE
                WHEN (success_count + failure_count) = 0 THEN 0.5
                ELSE (success_count * 1.0) / (success_count + failure_count)
            END
            WHERE issue_signature = ? AND action_id = ?
            """,
            (issue_signature, action["id"]),
        )
        conn.commit()
