"""SQLite-backed content-addressed store for memtrail."""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path
from typing import Iterator, Optional

from memtrail.types import Commit, Snapshot, canonical_json


SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    hash TEXT PRIMARY KEY,
    content TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS commits (
    hash TEXT PRIMARY KEY,
    parent_hash TEXT,
    snapshot_hash TEXT NOT NULL,
    author TEXT NOT NULL,
    message TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    FOREIGN KEY (snapshot_hash) REFERENCES snapshots(hash),
    FOREIGN KEY (parent_hash) REFERENCES commits(hash)
);

CREATE INDEX IF NOT EXISTS idx_commits_parent ON commits(parent_hash);
CREATE INDEX IF NOT EXISTS idx_commits_timestamp ON commits(timestamp);

CREATE TABLE IF NOT EXISTS refs (
    name TEXT PRIMARY KEY,
    commit_hash TEXT NOT NULL,
    FOREIGN KEY (commit_hash) REFERENCES commits(hash)
);
"""


def default_db_path(repo_name: str) -> Path:
    base = Path(os.environ.get("MEMTRAIL_HOME", Path.home() / ".memtrail"))
    base.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in repo_name)
    return base / f"{safe}.db"


class Store:
    """Thin SQLite wrapper. Thread-safe via a per-instance lock."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---- snapshots ----

    def put_snapshot(self, snapshot: Snapshot) -> str:
        h = snapshot.hash
        content = canonical_json(snapshot.to_dict())
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO snapshots (hash, content) VALUES (?, ?)",
                (h, content),
            )
            self._conn.commit()
        return h

    def get_snapshot(self, snapshot_hash: str) -> Optional[Snapshot]:
        with self._lock:
            row = self._conn.execute(
                "SELECT content FROM snapshots WHERE hash = ?", (snapshot_hash,)
            ).fetchone()
        if not row:
            return None
        import json

        return Snapshot.from_dict(json.loads(row["content"]))

    # ---- commits ----

    def put_commit(self, commit: Commit) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO commits
                (hash, parent_hash, snapshot_hash, author, message, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    commit.hash,
                    commit.parent_hash,
                    commit.snapshot_hash,
                    commit.author,
                    commit.message,
                    commit.timestamp,
                ),
            )
            self._conn.commit()

    def get_commit(self, commit_hash: str) -> Optional[Commit]:
        # Support short-hash prefix lookup (≥4 chars).
        if len(commit_hash) < 4:
            return None
        with self._lock:
            if len(commit_hash) == 64:
                row = self._conn.execute(
                    "SELECT * FROM commits WHERE hash = ?", (commit_hash,)
                ).fetchone()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM commits WHERE hash LIKE ? LIMIT 2",
                    (commit_hash + "%",),
                ).fetchall()
                if len(rows) != 1:
                    return None
                row = rows[0]
        if not row:
            return None
        return self._row_to_commit(row)

    def iter_commits_newest_first(self, limit: Optional[int] = None) -> Iterator[Commit]:
        sql = "SELECT * FROM commits ORDER BY timestamp DESC, hash DESC"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
        for row in rows:
            yield self._row_to_commit(row)

    def iter_commits_oldest_first(self) -> Iterator[Commit]:
        sql = "SELECT * FROM commits ORDER BY timestamp ASC, hash ASC"
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
        for row in rows:
            yield self._row_to_commit(row)

    def walk_ancestors(self, commit_hash: str) -> Iterator[Commit]:
        """Yield commit and its ancestors via parent pointers, newest first."""
        cur = self.get_commit(commit_hash)
        while cur is not None:
            yield cur
            if cur.parent_hash is None:
                break
            cur = self.get_commit(cur.parent_hash)

    @staticmethod
    def _row_to_commit(row: sqlite3.Row) -> Commit:
        return Commit(
            hash=row["hash"],
            parent_hash=row["parent_hash"],
            snapshot_hash=row["snapshot_hash"],
            author=row["author"],
            message=row["message"],
            timestamp=row["timestamp"],
        )

    # ---- refs ----

    def set_ref(self, name: str, commit_hash: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO refs (name, commit_hash) VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET commit_hash = excluded.commit_hash",
                (name, commit_hash),
            )
            self._conn.commit()

    def get_ref(self, name: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT commit_hash FROM refs WHERE name = ?", (name,)
            ).fetchone()
        return row["commit_hash"] if row else None

    def list_refs(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT name, commit_hash FROM refs").fetchall()
        return {row["name"]: row["commit_hash"] for row in rows}
