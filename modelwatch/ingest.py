from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from typing import Any

from modelwatch.collectors.http import HttpCollector, SourceNotConfigured
from modelwatch.collectors.registry import all_sources
from modelwatch.config import Settings
from modelwatch.db import Database
from modelwatch.domain import SourceSpec


class CollectionSanityError(RuntimeError):
    pass


class IngestionService:
    def __init__(self, database: Database, settings: Settings):
        self.database = database
        self.settings = settings
        self.sources = {source.id: source for source in all_sources()}
        self.collector = HttpCollector(timeout=settings.request_timeout_seconds, user_agent=settings.user_agent)
        self._source_locks = {source_id: asyncio.Lock() for source_id in self.sources}

    def configured(self, source: SourceSpec) -> bool:
        return not source.credential_env or bool(os.getenv(source.credential_env, "").strip())

    async def run_source(self, source_id: str) -> dict[str, Any]:
        source = self.sources[source_id]
        if not self.configured(source):
            return {"source_id": source_id, "status": "not_configured", "credential_env": source.credential_env}
        async with self._source_locks[source_id]:
            state = self.database.source(source_id)
            run_id = self.database.start_run(source_id)
            try:
                result = await self.collector.collect(source, state)
                if not result.not_modified and not result.candidates:
                    raise CollectionSanityError("source returned successfully but yielded zero recognizable model records")
                counts = self.database.ingest(source_id, result.candidates)
                self.database.record_source_success(source_id, result, self.settings.poll_seconds)
                self.database.finish_run(
                    run_id,
                    observed=counts["observed"],
                    new_models=counts["new_models"],
                    new_events=counts["new_events"],
                )
                return {"source_id": source_id, "status": "not_modified" if result.not_modified else "success", **counts}
            except Exception as exc:
                failures = int(state.get("consecutive_failures") or 0) + 1
                backoff = min(self.settings.poll_seconds * (2 ** min(failures, 5)), 3600)
                self.database.fail_run(run_id, source_id, f"{type(exc).__name__}: {exc}", backoff)
                return {"source_id": source_id, "status": "failed", "error": f"{type(exc).__name__}: {exc}"}

    async def run_all(self, *, due_only: bool = False) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        selected: list[str] = []
        for source_id, source in self.sources.items():
            if not self.configured(source):
                selected.append(source_id)
                continue
            if due_only:
                row = self.database.source(source_id)
                next_poll = row.get("next_poll_at")
                if next_poll:
                    try:
                        parsed = datetime.fromisoformat(next_poll.replace("Z", "+00:00"))
                        if parsed.replace(tzinfo=parsed.tzinfo or timezone.utc) > now:
                            continue
                    except ValueError:
                        pass
            selected.append(source_id)
        return await asyncio.gather(*(self.run_source(source_id) for source_id in selected))


class PollScheduler:
    def __init__(self, service: IngestionService):
        self.service = service
        self._stop = asyncio.Event()

    async def run(self) -> None:
        while not self._stop.is_set():
            await self.service.run_all(due_only=True)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=min(self.service.settings.poll_seconds, 30))
            except TimeoutError:
                pass

    def stop(self) -> None:
        self._stop.set()

