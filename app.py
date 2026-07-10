"""Vercel ASGI entrypoint.

Vercel Functions have ephemeral local storage, so the hosted demo uses /tmp and
disables the in-process scheduler. On cold start the DB at /tmp is empty, so
api.create_app() automatically seeds from the bundled seed.json — visitors
always see a populated model registry without needing to scan.

Use the Docker deployment with a persistent volume for durable, real-time
collection. Manual scans remain available from the UI.
"""

from __future__ import annotations

import os
from pathlib import Path

from modelwatch.api import create_app
from modelwatch.config import Settings


settings = Settings(
    database_path=Path(os.getenv("MODELWATCH_DATABASE_PATH", "/tmp/modelwatch.db")),
    poll_seconds=max(30, int(os.getenv("MODELWATCH_POLL_SECONDS", "300"))),
    auto_poll=False,
    request_timeout_seconds=float(os.getenv("MODELWATCH_REQUEST_TIMEOUT_SECONDS", "30")),
)

app = create_app(settings)
