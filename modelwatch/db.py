from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

from modelwatch.domain import Candidate, CollectionResult, SourceSpec, iso, normalize_model_id


SCHEMA = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY,
  provider TEXT NOT NULL,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  url TEXT NOT NULL,
  credential_env TEXT,
  baselined INTEGER NOT NULL DEFAULT 0,
  etag TEXT,
  last_modified TEXT,
  content_hash TEXT,
  last_checked_at TEXT,
  last_success_at TEXT,
  next_poll_at TEXT,
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  last_error TEXT
);

CREATE TABLE IF NOT EXISTS models (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  provider TEXT NOT NULL,
  model_id TEXT NOT NULL,
  display_name TEXT,
  lifecycle TEXT NOT NULL DEFAULT 'active',
  stage TEXT,
  released_at TEXT,
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  metadata_json TEXT NOT NULL DEFAULT '{}',
  UNIQUE(provider, model_id)
);

CREATE TABLE IF NOT EXISTS aliases (
  provider TEXT NOT NULL,
  alias TEXT NOT NULL,
  target_model_id TEXT,
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  PRIMARY KEY(provider, alias)
);

CREATE TABLE IF NOT EXISTS evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  model_id INTEGER REFERENCES models(id) ON DELETE CASCADE,
  provider TEXT NOT NULL,
  observed_model_id TEXT NOT NULL,
  source_id TEXT NOT NULL REFERENCES sources(id),
  kind TEXT NOT NULL,
  source_url TEXT NOT NULL,
  observed_at TEXT NOT NULL,
  released_at TEXT,
  excerpt TEXT NOT NULL DEFAULT '',
  raw_json TEXT NOT NULL DEFAULT '{}',
  evidence_hash TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_key TEXT NOT NULL UNIQUE,
  type TEXT NOT NULL,
  provider TEXT NOT NULL,
  model_id TEXT NOT NULL,
  occurred_at TEXT,
  detected_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending', 'suppressed', 'delivered')),
  payload_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS outbox (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  destination TEXT NOT NULL DEFAULT 'default',
  status TEXT NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0,
  available_at TEXT NOT NULL,
  delivered_at TEXT,
  last_error TEXT,
  UNIQUE(event_id, destination)
);

CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT NOT NULL REFERENCES sources(id),
  started_at TEXT NOT NULL,
  finished_at TEXT,
  status TEXT NOT NULL,
  observed_count INTEGER NOT NULL DEFAULT 0,
  new_models INTEGER NOT NULL DEFAULT 0,
  new_events INTEGER NOT NULL DEFAULT 0,
  error TEXT
);

CREATE INDEX IF NOT EXISTS idx_models_first_seen ON models(first_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_events_detected ON events(detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_evidence_model ON evidence(model_id);
CREATE INDEX IF NOT EXISTS idx_runs_started ON runs(started_at DESC);
"""

CHANGELOG_BACKDATING = timedelta(days=7)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(SCHEMA)
                conn.commit()
            finally:
                conn.close()

    def sync_sources(self, sources: Iterable[SourceSpec]) -> None:
        with self.transaction() as conn:
            for source in sources:
                conn.execute(
                    """INSERT INTO sources(id, provider, name, kind, url, credential_env)
                       VALUES(?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET provider=excluded.provider, name=excluded.name,
                         kind=excluded.kind, url=excluded.url, credential_env=excluded.credential_env""",
                    (source.id, source.provider, source.name, source.kind, source.url, source.credential_env),
                )

    def source(self, source_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        if row is None:
            raise KeyError(source_id)
        return dict(row)

    def sources(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM sources ORDER BY provider, kind")]

    def start_run(self, source_id: str) -> int:
        with self.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO runs(source_id, started_at, status) VALUES(?, ?, 'running')",
                (source_id, now_iso()),
            )
            return int(cursor.lastrowid)

    def finish_run(self, run_id: int, *, observed: int, new_models: int, new_events: int) -> None:
        with self.transaction() as conn:
            conn.execute(
                """UPDATE runs SET finished_at=?, status='success', observed_count=?,
                   new_models=?, new_events=? WHERE id=?""",
                (now_iso(), observed, new_models, new_events, run_id),
            )

    def fail_run(self, run_id: int, source_id: str, error: str, backoff_seconds: int) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE runs SET finished_at=?, status='failed', error=? WHERE id=?",
                (now_iso(), error[:2000], run_id),
            )
            conn.execute(
                """UPDATE sources SET last_checked_at=?, consecutive_failures=consecutive_failures+1,
                   last_error=?, next_poll_at=datetime('now', ? || ' seconds') WHERE id=?""",
                (now_iso(), error[:2000], str(backoff_seconds), source_id),
            )

    def record_source_success(self, source_id: str, result: CollectionResult, poll_seconds: int) -> None:
        with self.transaction() as conn:
            conn.execute(
                """UPDATE sources SET baselined=1, etag=COALESCE(?, etag),
                   last_modified=COALESCE(?, last_modified), content_hash=COALESCE(?, content_hash),
                   last_checked_at=?, last_success_at=?, next_poll_at=datetime('now', ? || ' seconds'),
                   consecutive_failures=0, last_error=NULL WHERE id=?""",
                (result.etag, result.last_modified, result.content_hash, now_iso(), now_iso(), str(poll_seconds), source_id),
            )

    def ingest(self, source_id: str, candidates: Iterable[Candidate]) -> dict[str, int]:
        counts = {"observed": 0, "new_models": 0, "new_events": 0, "new_evidence": 0}
        candidate_rows = list(candidates)
        candidate_rows.sort(key=lambda candidate: candidate.released_at or candidate.observed_at)
        with self.transaction() as conn:
            source = conn.execute("SELECT baselined, kind, last_success_at FROM sources WHERE id=?", (source_id,)).fetchone()
            if source is None:
                raise KeyError(source_id)
            is_baselined = bool(source["baselined"])
            history_cutoff = None
            if source["kind"] == "changelog" and source["last_success_at"]:
                last_success = datetime.fromisoformat(source["last_success_at"].replace("Z", "+00:00"))
                history_cutoff = last_success - CHANGELOG_BACKDATING

            for candidate in candidate_rows:
                counts["observed"] += 1
                if conn.execute("SELECT 1 FROM evidence WHERE evidence_hash=?", (candidate.evidence_hash,)).fetchone():
                    continue
                provider = candidate.provider.lower()
                model_name = candidate.normalized_id
                observed = iso(candidate.observed_at) or now_iso()
                is_history = bool(history_cutoff and candidate.released_at and candidate.released_at < history_cutoff)
                alert_status = "pending" if is_baselined and not is_history else "suppressed"

                if candidate.kind == "alias":
                    old = conn.execute(
                        "SELECT target_model_id FROM aliases WHERE provider=? AND alias=?",
                        (provider, model_name),
                    ).fetchone()
                    target = normalize_model_id(candidate.alias_target) if candidate.alias_target else None
                    conn.execute(
                        """INSERT INTO aliases(provider, alias, target_model_id, first_seen_at, last_seen_at)
                           VALUES(?, ?, ?, ?, ?)
                           ON CONFLICT(provider, alias) DO UPDATE SET target_model_id=excluded.target_model_id,
                             last_seen_at=excluded.last_seen_at""",
                        (provider, model_name, target, observed, observed),
                    )
                    self._insert_evidence(conn, None, candidate)
                    if is_baselined and (old is None or old["target_model_id"] != target):
                        counts["new_events"] += self._insert_event(
                            conn,
                            f"alias:{provider}:{model_name}:{target or 'unknown'}",
                            "alias_changed",
                            provider,
                            model_name,
                            observed,
                            alert_status,
                            {"target_model_id": target, "source_id": source_id},
                        )
                    continue

                row = conn.execute(
                    "SELECT * FROM models WHERE provider=? AND model_id=?", (provider, model_name)
                ).fetchone()
                released_at = iso(candidate.released_at)
                if row is None:
                    cursor = conn.execute(
                        """INSERT INTO models(provider, model_id, display_name, lifecycle, stage,
                           released_at, first_seen_at, last_seen_at, metadata_json)
                           VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            provider,
                            model_name,
                            candidate.display_name,
                            candidate.lifecycle,
                            candidate.stage,
                            released_at,
                            observed,
                            observed,
                            json.dumps(candidate.raw, sort_keys=True),
                        ),
                    )
                    database_model_id = int(cursor.lastrowid)
                    counts["new_models"] += 1
                    event_type = "model_released" if candidate.kind in {"release", "inventory"} else "model_lifecycle_changed"
                    status = alert_status if event_type == "model_released" else "suppressed"
                    counts["new_events"] += self._insert_event(
                        conn,
                        f"first:{provider}:{model_name}",
                        event_type,
                        provider,
                        model_name,
                        released_at or observed,
                        status,
                        {"source_id": source_id, "stage": candidate.stage, "lifecycle": candidate.lifecycle},
                    )
                else:
                    database_model_id = int(row["id"])
                    new_stage = candidate.stage or row["stage"]
                    new_lifecycle = candidate.lifecycle or row["lifecycle"]
                    if is_history and candidate.kind == "release":
                        new_lifecycle = row["lifecycle"]
                    conn.execute(
                        """UPDATE models SET display_name=COALESCE(?, display_name), lifecycle=?, stage=?,
                           released_at=COALESCE(released_at, ?), last_seen_at=? WHERE id=?""",
                        (candidate.display_name, new_lifecycle, new_stage, released_at, observed, database_model_id),
                    )
                    if is_baselined and row["stage"] and candidate.stage and row["stage"] != candidate.stage:
                        counts["new_events"] += self._insert_event(
                            conn,
                            f"stage:{provider}:{model_name}:{candidate.stage}",
                            "model_stage_changed",
                            provider,
                            model_name,
                            observed,
                            alert_status,
                            {"from": row["stage"], "to": candidate.stage, "source_id": source_id},
                        )
                    if is_baselined and row["lifecycle"] != new_lifecycle:
                        counts["new_events"] += self._insert_event(
                            conn,
                            f"lifecycle:{provider}:{model_name}:{new_lifecycle}",
                            "model_lifecycle_changed",
                            provider,
                            model_name,
                            observed,
                            alert_status,
                            {"from": row["lifecycle"], "to": new_lifecycle, "source_id": source_id},
                        )

                counts["new_evidence"] += self._insert_evidence(conn, database_model_id, candidate)
        return counts

    @staticmethod
    def _insert_evidence(conn: sqlite3.Connection, database_model_id: int | None, candidate: Candidate) -> int:
        cursor = conn.execute(
            """INSERT OR IGNORE INTO evidence(model_id, provider, observed_model_id, source_id, kind,
               source_url, observed_at, released_at, excerpt, raw_json, evidence_hash)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                database_model_id,
                candidate.provider.lower(),
                candidate.normalized_id,
                candidate.source_id,
                candidate.kind,
                candidate.source_url,
                iso(candidate.observed_at),
                iso(candidate.released_at),
                candidate.excerpt[:4000],
                candidate.raw_json(),
                candidate.evidence_hash,
            ),
        )
        return int(cursor.rowcount > 0)

    @staticmethod
    def _insert_event(
        conn: sqlite3.Connection,
        event_key: str,
        event_type: str,
        provider: str,
        model_id: str,
        occurred_at: str,
        status: str,
        payload: dict[str, Any],
    ) -> int:
        cursor = conn.execute(
            """INSERT OR IGNORE INTO events(event_key, type, provider, model_id, occurred_at,
               detected_at, status, payload_json) VALUES(?, ?, ?, ?, ?, ?, ?, ?)""",
            (event_key, event_type, provider, model_id, occurred_at, now_iso(), status, json.dumps(payload, sort_keys=True)),
        )
        if cursor.rowcount > 0 and status == "pending":
            event_id = int(cursor.lastrowid)
            conn.execute(
                "INSERT OR IGNORE INTO outbox(event_id, available_at) VALUES(?, ?)",
                (event_id, now_iso()),
            )
        return int(cursor.rowcount > 0)

    def query_models(self, provider: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        sql = """SELECT m.*, COUNT(e.id) AS evidence_count FROM models m
                 LEFT JOIN evidence e ON e.model_id=m.id"""
        params: list[Any] = []
        if provider:
            sql += " WHERE m.provider=?"
            params.append(provider.lower())
        sql += " GROUP BY m.id ORDER BY COALESCE(m.released_at, m.first_seen_at) DESC LIMIT ?"
        params.append(min(max(limit, 1), 1000))
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(sql, params)]

    def query_events(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        sql = "SELECT * FROM events"
        params: list[Any] = []
        if status:
            sql += " WHERE status=?"
            params.append(status)
        sql += " ORDER BY detected_at DESC LIMIT ?"
        params.append(min(max(limit, 1), 1000))
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(sql, params)]

    def query_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,))]

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            return {
                "models": conn.execute("SELECT COUNT(*) FROM models").fetchone()[0],
                "providers": conn.execute("SELECT COUNT(DISTINCT provider) FROM models").fetchone()[0],
                "pending_events": conn.execute("SELECT COUNT(*) FROM events WHERE status='pending'").fetchone()[0],
                "healthy_sources": conn.execute("SELECT COUNT(*) FROM sources WHERE last_success_at IS NOT NULL AND consecutive_failures=0").fetchone()[0],
                "sources": conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0],
                "last_success_at": conn.execute("SELECT MAX(last_success_at) FROM sources").fetchone()[0],
            }
