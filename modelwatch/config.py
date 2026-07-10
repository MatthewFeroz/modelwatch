from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class Settings:
    database_path: Path
    poll_seconds: int
    auto_poll: bool
    request_timeout_seconds: float
    user_agent: str = "ModelWatch/0.1 (authoritative model release monitor)"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_path=Path(os.getenv("MODELWATCH_DATABASE_PATH", "data/modelwatch.db")),
            poll_seconds=max(30, int(os.getenv("MODELWATCH_POLL_SECONDS", "300"))),
            auto_poll=_bool("MODELWATCH_AUTO_POLL", True),
            request_timeout_seconds=float(os.getenv("MODELWATCH_REQUEST_TIMEOUT_SECONDS", "30")),
        )

