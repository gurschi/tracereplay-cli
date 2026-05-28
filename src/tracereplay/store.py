"""SQLite persistence for replay results."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable

from tracereplay.replay import ReplayResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS replay_result (
    request_id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    attempts INTEGER NOT NULL CHECK (attempts > 0),
    final_status INTEGER NOT NULL,
    outcome TEXT NOT NULL
);
"""

UPSERT = """
INSERT INTO replay_result (request_id, url, attempts, final_status, outcome)
VALUES (?, ?, ?, ?, ?)
ON CONFLICT(request_id) DO UPDATE SET
    url = excluded.url,
    attempts = excluded.attempts,
    final_status = excluded.final_status,
    outcome = excluded.outcome;
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.executescript(SCHEMA)
    return connection


def save_results(connection: sqlite3.Connection, results: Iterable[ReplayResult]) -> int:
    rows = [(r.request_id, r.url, r.attempts, r.final_status, r.outcome) for r in results]
    with connection:
        connection.executemany(UPSERT, rows)
    return len(rows)


def load_results(connection: sqlite3.Connection) -> list[ReplayResult]:
    cursor = connection.execute(
        "SELECT request_id, url, attempts, final_status, outcome "
        "FROM replay_result ORDER BY request_id"
    )
    return [ReplayResult(*row) for row in cursor.fetchall()]


def outcome_counts(connection: sqlite3.Connection) -> dict[str, int]:
    cursor = connection.execute(
        "SELECT outcome, COUNT(*) FROM replay_result GROUP BY outcome ORDER BY outcome"
    )
    return {outcome: count for outcome, count in cursor.fetchall()}
