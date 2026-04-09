from __future__ import annotations

import json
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
"""


def init_assistant_db() -> None:
    with get_connection() as conn:
        conn.executescript(CREATE_ASSISTANT_TABLES_SQL)
        conn.commit()


def _serialize_action(action: dict[str, Any]) -> str:
    return json.dumps(action, ensure_ascii=True, sort_keys=True)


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
