import json
import sqlite3
from datetime import datetime
from pathlib import Path


class KnowledgeBase:
    def __init__(self, db_file: str = "knowledgebase.db"):
        self.db_path = Path(__file__).resolve().parent / db_file
        self._init_db()

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS solutions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_signature TEXT NOT NULL,
                    solution_text TEXT NOT NULL,
                    success_count INTEGER NOT NULL DEFAULT 0,
                    failure_count INTEGER NOT NULL DEFAULT 0,
                    score REAL NOT NULL DEFAULT 0.5,
                    last_used TEXT,
                    UNIQUE(issue_signature, solution_text)
                )
                """
            )
            conn.commit()

    def _serialize_solution(self, solution):
        if isinstance(solution, dict):
            return json.dumps(solution, ensure_ascii=True, sort_keys=True)
        return str(solution).strip()

    def seed(self, issue_signature: str, solution_text):
        solution_text = self._serialize_solution(solution_text)
        if not solution_text:
            return
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO solutions(issue_signature, solution_text, score) VALUES(?, ?, 0.5)",
                (issue_signature, solution_text),
            )
            conn.commit()

    def delete_matching(self, issue_signature: str, patterns: list[str]):
        if not patterns:
            return
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, solution_text FROM solutions WHERE issue_signature = ?",
                (issue_signature,),
            ).fetchall()
            to_delete = []
            lowered_patterns = [pattern.lower() for pattern in patterns]
            for row_id, solution_text in rows:
                text = str(solution_text).lower()
                if any(pattern in text for pattern in lowered_patterns):
                    to_delete.append((row_id,))
            if to_delete:
                conn.executemany("DELETE FROM solutions WHERE id = ?", to_delete)
                conn.commit()

    def top(self, issue_signature: str, limit: int = 8):
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT solution_text, success_count, failure_count, score
                FROM solutions
                WHERE issue_signature = ?
                ORDER BY score DESC, success_count DESC, failure_count ASC
                LIMIT ?
                """,
                (issue_signature, limit),
            ).fetchall()
        return [
            {
                "solution": r[0],
                "success": r[1],
                "failure": r[2],
                "score": round(r[3], 2),
            }
            for r in rows
        ]

    def feedback(self, issue_signature: str, solution_text, worked: bool):
        solution_text = self._serialize_solution(solution_text)
        if not solution_text:
            return
        self.seed(issue_signature, solution_text)

        with self._connect() as conn:
            if worked:
                conn.execute(
                    "UPDATE solutions SET success_count=success_count+1, last_used=? WHERE issue_signature=? AND solution_text=?",
                    (datetime.utcnow().isoformat(), issue_signature, solution_text),
                )
            else:
                conn.execute(
                    "UPDATE solutions SET failure_count=failure_count+1, last_used=? WHERE issue_signature=? AND solution_text=?",
                    (datetime.utcnow().isoformat(), issue_signature, solution_text),
                )

            conn.execute(
                """
                UPDATE solutions
                SET score = CASE
                    WHEN (success_count + failure_count) = 0 THEN 0.5
                    ELSE (success_count * 1.0) / (success_count + failure_count)
                END
                WHERE issue_signature=? AND solution_text=?
                """,
                (issue_signature, solution_text),
            )
            conn.commit()
