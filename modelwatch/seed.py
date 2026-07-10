"""Seed the database from bundled seed data when empty.

Ships with the package so Vercel (ephemeral /tmp) and any fresh install
show real data immediately, without requiring an initial scan.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _seed_path() -> Path:
    return Path(__file__).with_name("static") / "seed.json"


def _has_models(db: Any) -> bool:
    """Check if the models table has any rows."""
    try:
        with db._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM models").fetchone()
            return row[0] > 0
    except Exception:
        return False


def seed_if_empty(db: Any) -> dict[str, int]:
    """Populate an empty database from the bundled seed file.

    Returns counts of what was imported.
    Idempotent — does nothing if data already exists.
    """
    if _has_models(db):
        return {"models": 0, "aliases": 0, "events": 0}

    seed_file = _seed_path()
    if not seed_file.exists():
        return {"models": 0, "aliases": 0, "events": 0}

    try:
        data = json.loads(seed_file.read_text())
    except Exception:
        return {"models": 0, "aliases": 0, "events": 0}

    models: list[dict[str, Any]] = data.get("models", [])
    aliases: list[dict[str, Any]] = data.get("aliases", [])
    events: list[dict[str, Any]] = data.get("events", [])

    if not models:
        return {"models": 0, "aliases": 0, "events": 0}

    counts = {"models": 0, "aliases": 0, "events": 0}

    with db.transaction() as conn:
        # Import models
        for m in models:
            metadata = m.get("metadata_json") or "{}"
            if isinstance(metadata, dict):
                metadata = json.dumps(metadata, sort_keys=True)
            try:
                cursor = conn.execute(
                    """INSERT OR IGNORE INTO models
                       (provider, model_id, display_name, lifecycle, stage,
                        released_at, first_seen_at, last_seen_at, metadata_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        m.get("provider", ""),
                        m.get("model_id", ""),
                        m.get("display_name"),
                        m.get("lifecycle", "active"),
                        m.get("stage"),
                        m.get("released_at"),
                        m.get("first_seen_at")
                        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                        m.get("last_seen_at")
                        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                        metadata,
                    ),
                )
                if cursor.rowcount > 0:
                    counts["models"] += 1
                    # Insert one synthetic evidence row so COUNT() in query_models is 1
                    model_db_id = cursor.lastrowid
                    # Map provider to a real source so FK passes
                    provider_to_source = {
                        "openai": "openai-changelog",
                        "anthropic": "anthropic-changelog",
                        "google": "google-changelog",
                        "mistral": "mistral-changelog",
                        "cohere": "cohere-changelog",
                    }
                    seed_source = provider_to_source.get(
                        m.get("provider", ""), "google-changelog"
                    )
                    try:
                        conn.execute(
                            """INSERT OR IGNORE INTO evidence
                               (model_id, provider, observed_model_id, source_id, kind,
                                source_url, observed_at, released_at, excerpt, raw_json, evidence_hash)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (
                                model_db_id,
                                m.get("provider", ""),
                                m.get("model_id", ""),
                                seed_source,
                                "inventory",
                                "https://github.com/MatthewFeroz/modelwatch",
                                m.get("first_seen_at")
                                or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                                m.get("released_at"),
                                f"Seeded model {m.get('model_id', '')}",
                                "{}",
                                f"seed-{m.get('provider','')}-{m.get('model_id','')}",
                            ),
                        )
                    except Exception:
                        pass
            except Exception:
                continue

        # Import aliases
        for alias in aliases:
            try:
                conn.execute(
                    """INSERT OR IGNORE INTO aliases
                       (provider, alias, target_model_id, first_seen_at, last_seen_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        alias.get("provider", ""),
                        alias.get("alias", ""),
                        alias.get("target_model_id"),
                        alias.get("first_seen_at")
                        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                        alias.get("last_seen_at")
                        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    ),
                )
                counts["aliases"] += 1
            except Exception:
                continue

        # Import recent events as suppressed so they don't show as pending
        for event in events:
            try:
                payload = event.get("payload_json") or "{}"
                if isinstance(payload, dict):
                    payload = json.dumps(payload, sort_keys=True)
                conn.execute(
                    """INSERT OR IGNORE INTO events
                       (event_key, type, provider, model_id, occurred_at, detected_at, status, payload_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        event.get(
                            "event_key",
                            f"seed-{event.get('provider','')}-{event.get('model_id','')}",
                        ),
                        event.get("type", "model_released"),
                        event.get("provider", ""),
                        event.get("model_id", ""),
                        event.get("occurred_at"),
                        event.get("detected_at")
                        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                        "suppressed",
                        payload,
                    ),
                )
                counts["events"] += 1
            except Exception:
                continue

        # Mark public (no-credential) sources as baselined
        for source_id in (
            "openai-changelog",
            "anthropic-changelog",
            "google-changelog",
            "mistral-changelog",
            "cohere-changelog",
        ):
            conn.execute(
                """UPDATE sources SET baselined = 1,
                   last_success_at = COALESCE(last_success_at, ?),
                   last_checked_at = COALESCE(last_checked_at, ?)
                   WHERE id = ?""",
                (
                    datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    source_id,
                ),
            )

    return counts
