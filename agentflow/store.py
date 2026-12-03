"""SQLite persistence for saved workflows, runs and run events.

Run state is stored two ways: an append-only ``run_events`` log (the source of truth, used to
replay a run to a late subscriber) and a ``runs.state`` snapshot (fast reads for the UI and the
history list). Per-token ``node_delta`` events are not persisted: the final output of each
node is in its ``node_succeeded`` event, so the log stays small.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .state import RUN_TERMINAL, summary

SCHEMA = """
CREATE TABLE IF NOT EXISTS workflows (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    spec        TEXT NOT NULL,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id          TEXT PRIMARY KEY,
    workflow_id TEXT,
    status      TEXT NOT NULL,
    created_at  REAL NOT NULL,
    state       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_created ON runs(created_at DESC);
CREATE TABLE IF NOT EXISTS run_events (
    run_id TEXT NOT NULL,
    seq    INTEGER NOT NULL,
    data   TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
"""


class Store:
    """Thread-safe wrapper over one SQLite connection (calls are short, so one lock is enough)."""

    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---------- workflows ----------
    def list_workflows(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, name, description, spec, created_at, updated_at FROM workflows ORDER BY updated_at DESC"
            ).fetchall()
        return [self._workflow(r) for r in rows]

    def get_workflow(self, workflow_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM workflows WHERE id = ?", (workflow_id,)).fetchone()
        return self._workflow(row) if row else None

    def save_workflow(self, spec: dict[str, Any], workflow_id: str | None = None) -> dict[str, Any]:
        now = time.time()
        workflow_id = workflow_id or "wf_" + uuid.uuid4().hex[:12]
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO workflows (id, name, description, spec, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET name=excluded.name, description=excluded.description,
                       spec=excluded.spec, updated_at=excluded.updated_at""",
                (workflow_id, spec["name"], spec.get("description", ""), json.dumps(spec), now, now),
            )
        saved = self.get_workflow(workflow_id)
        assert saved is not None
        return saved

    def delete_workflow(self, workflow_id: str) -> bool:
        with self._lock, self._db:
            cur = self._db.execute("DELETE FROM workflows WHERE id = ?", (workflow_id,))
        return cur.rowcount > 0

    @staticmethod
    def _workflow(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "spec": json.loads(row["spec"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # ---------- runs ----------
    def save_run(self, state: dict[str, Any]) -> None:
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO runs (id, workflow_id, status, created_at, state) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET status=excluded.status, state=excluded.state""",
                (state["id"], state["workflow_id"], state["status"], state["created_at"], json.dumps(state)),
            )

    def append_event(self, run_id: str, event: dict[str, Any]) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO run_events (run_id, seq, data) VALUES (?, ?, ?)",
                (run_id, event["seq"], json.dumps(event)),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT state FROM runs WHERE id = ?", (run_id,)).fetchone()
        return json.loads(row["state"]) if row else None

    def events_after(self, run_id: str, after: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT data FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq", (run_id, after)
            ).fetchall()
        return [json.loads(r["data"]) for r in rows]

    def list_runs(self, limit: int = 50, workflow_id: str | None = None) -> list[dict[str, Any]]:
        sql, args = "SELECT state FROM runs", []
        if workflow_id:
            sql += " WHERE workflow_id = ?"
            args.append(workflow_id)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [summary(json.loads(r["state"])) for r in rows]

    def mark_interrupted(self) -> int:
        """On startup: runs that were in flight when the process died can never finish."""
        with self._lock:
            rows = self._db.execute("SELECT state FROM runs WHERE status IN ('queued', 'running')").fetchall()
        count = 0
        for r in rows:
            state = json.loads(r["state"])
            state["status"] = "interrupted"
            state["error"] = "the server restarted while this run was in progress"
            state["finished_at"] = state["finished_at"] or time.time()
            for node in state["nodes"].values():
                if node["status"] in ("pending", "running", "retrying"):
                    node["status"] = "cancelled"
            self.save_run(state)
            count += 1
        return count

    def prune_runs(self, keep: int) -> int:
        """Keep the newest ``keep`` finished runs (free hosting has small disks)."""
        with self._lock, self._db:
            old = self._db.execute(
                "SELECT id FROM runs WHERE status IN ({}) ORDER BY created_at DESC LIMIT -1 OFFSET ?".format(
                    ",".join("?" * len(RUN_TERMINAL))
                ),
                (*sorted(RUN_TERMINAL), keep),
            ).fetchall()
            ids = [r["id"] for r in old]
            for run_id in ids:
                self._db.execute("DELETE FROM run_events WHERE run_id = ?", (run_id,))
                self._db.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        return len(ids)
