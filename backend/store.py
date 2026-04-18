from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

from runtime_paths import runtime_data_dir

BASE_DIR = runtime_data_dir()
DB_PATH = BASE_DIR / "ctrl_you.db"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                error_message TEXT NOT NULL,
                language TEXT NOT NULL,
                severity TEXT NOT NULL,
                explanation TEXT NOT NULL,
                fix TEXT NOT NULL,
                causes_json TEXT NOT NULL,
                confidence INTEGER NOT NULL,
                resources_json TEXT NOT NULL DEFAULT '[]',
                source TEXT NOT NULL DEFAULT 'text',
                extracted_text TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS fix_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                analysis_id INTEGER,
                created_at TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_seconds REAL NOT NULL,
                steps_json TEXT NOT NULL,
                FOREIGN KEY (analysis_id) REFERENCES analyses (id)
            );
            """
        )

        columns = {row[1] for row in conn.execute("PRAGMA table_info(analyses)").fetchall()}
        if "resources_json" not in columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN resources_json TEXT NOT NULL DEFAULT '[]'")
        if "source" not in columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN source TEXT NOT NULL DEFAULT 'text'")
        if "extracted_text" not in columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN extracted_text TEXT NOT NULL DEFAULT ''")
        conn.commit()


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def map_analysis_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "timestamp": row["created_at"],
        "error_message": row["error_message"],
        "language": row["language"],
        "severity": row["severity"],
        "explanation": row["explanation"],
        "fix": row["fix"],
        "causes": json.loads(row["causes_json"] or "[]"),
        "confidence": row["confidence"],
        "resources": json.loads(row["resources_json"] or "[]"),
        "source": row["source"] if "source" in row.keys() else "text",
        "extracted_text": row["extracted_text"] if "extracted_text" in row.keys() else "",
    }


def fetch_analysis(analysis_id: int) -> Optional[dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
    return map_analysis_row(row) if row else None


def insert_analysis(
    error_message: str,
    analysis: dict[str, Any],
    *,
    source: str = "text",
    extracted_text: str = "",
) -> dict[str, Any]:
    timestamp = utc_now()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO analyses (
                created_at,
                error_message,
                language,
                severity,
                explanation,
                fix,
                causes_json,
                confidence,
                resources_json,
                source,
                extracted_text
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp,
                error_message,
                analysis["language"],
                analysis["severity"],
                analysis["explanation"],
                analysis["fix"],
                json.dumps(analysis["causes"]),
                analysis["confidence"],
                json.dumps(analysis.get("resources", [])),
                source or "text",
                extracted_text or "",
            ),
        )
        analysis_id = cursor.lastrowid
        conn.commit()
    stored = fetch_analysis(analysis_id)
    if stored is None:
        raise RuntimeError("analysis could not be stored")
    return stored


def fetch_history(limit: int = 100, severity: str = "", search: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []

    if severity and severity.lower() != "all":
        clauses.append("severity = ?")
        params.append(severity.lower())

    if search:
        search_term = f"%{search.lower()}%"
        clauses.append(
            "("
            "LOWER(error_message) LIKE ? OR "
            "LOWER(explanation) LIKE ? OR "
            "LOWER(fix) LIKE ? OR "
            "LOWER(causes_json) LIKE ? OR "
            "LOWER(extracted_text) LIKE ?"
            ")"
        )
        params.extend([search_term, search_term, search_term, search_term, search_term])

    query = "SELECT * FROM analyses"
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY datetime(created_at) DESC, id DESC LIMIT ?"
    params.append(limit)

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [map_analysis_row(row) for row in rows]


def delete_analysis(analysis_id: int) -> bool:
    with get_connection() as conn:
        conn.execute("DELETE FROM fix_runs WHERE analysis_id = ?", (analysis_id,))
        cursor = conn.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))
        conn.commit()
    return cursor.rowcount > 0


def clear_history() -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM fix_runs")
        conn.execute("DELETE FROM analyses")
        conn.commit()


def history_count() -> int:
    with get_connection() as conn:
        row = conn.execute("SELECT COUNT(*) AS count FROM analyses").fetchone()
    return int(row["count"]) if row else 0


def critical_count() -> int:
    with get_connection() as conn:
        row = conn.execute("SELECT COUNT(*) AS count FROM analyses WHERE severity = 'critical'").fetchone()
    return int(row["count"]) if row else 0


def fixes_applied_count() -> int:
    with get_connection() as conn:
        row = conn.execute("SELECT COUNT(*) AS count FROM fix_runs WHERE status = 'applied'").fetchone()
    return int(row["count"]) if row else 0


def average_fix_time() -> float:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT AVG(duration_seconds) AS avg_duration FROM fix_runs WHERE status = 'applied'"
        ).fetchone()
    avg_duration = row["avg_duration"] if row else 0
    return round(float(avg_duration or 0), 2)


def recent_activity_score() -> int:
    with get_connection() as conn:
        analyses_row = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM analyses
            WHERE datetime(created_at) >= datetime('now', '-1 day')
            """
        ).fetchone()
        fixes_row = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM fix_runs
            WHERE datetime(created_at) >= datetime('now', '-1 day')
            """
        ).fetchone()

    recent_events = int((analyses_row["count"] if analyses_row else 0) + (fixes_row["count"] if fixes_row else 0))
    if recent_events == 0:
        return 8
    return min(100, 8 + recent_events * 12)


def store_fix_run(analysis_id: Optional[int], steps: list[dict[str, Any]], duration_seconds: float) -> None:
    created_at = utc_now()
    completed_at = utc_now()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO fix_runs (
                analysis_id,
                created_at,
                completed_at,
                status,
                duration_seconds,
                steps_json
            )
            VALUES (?, ?, ?, 'applied', ?, ?)
            """,
            (
                analysis_id,
                created_at,
                completed_at,
                duration_seconds,
                json.dumps(steps),
            ),
        )
        conn.commit()
