from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse

from modelwatch.collectors.registry import all_sources
from modelwatch.config import Settings
from modelwatch.db import Database
from modelwatch.ingest import IngestionService, PollScheduler
from modelwatch.seed import seed_if_empty


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    database = Database(settings.database_path)
    database.initialize()
    database.sync_sources(all_sources())
    seed_result = seed_if_empty(database)
    if seed_result["models"] > 0:
        import logging

        logging.getLogger("modelwatch").info("Seeded %s models from bundled data", seed_result["models"])
    ingestion = IngestionService(database, settings)
    scheduler = PollScheduler(ingestion)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(scheduler.run()) if settings.auto_poll else None
        yield
        if task:
            scheduler.stop()
            await task

    app = FastAPI(title="ModelWatch", version="0.1.0", lifespan=lifespan)
    app.state.database = database
    app.state.ingestion = ingestion

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        stats = database.stats()
        failed = [source for source in database.sources() if source["consecutive_failures"] > 0]
        stats["status"] = "degraded" if failed else "ok"
        stats["failed_sources"] = len(failed)
        return stats

    @app.get("/api/models")
    def models(provider: str | None = None, limit: int = Query(100, ge=1, le=1000)) -> list[dict[str, Any]]:
        return database.query_models(provider, limit)

    @app.get("/api/events")
    def events(status: str | None = None, limit: int = Query(100, ge=1, le=1000)) -> list[dict[str, Any]]:
        if status and status not in {"pending", "suppressed", "delivered"}:
            raise HTTPException(400, "invalid event status")
        return database.query_events(status, limit)

    @app.get("/api/sources")
    def sources() -> list[dict[str, Any]]:
        specs = {source.id: source for source in all_sources()}
        rows = database.sources()
        filtered = []
        for row in rows:
            spec = specs.get(row["id"])
            if spec is None:
                # Skip synthetic rows like 'seed' that aren't real collectors
                continue
            row["configured"] = not spec.credential_env or bool(os.getenv(spec.credential_env, "").strip())
            row["credential_env"] = spec.credential_env
            filtered.append(row)
        return filtered

    @app.get("/api/runs")
    def runs(limit: int = Query(100, ge=1, le=1000)) -> list[dict[str, Any]]:
        return database.query_runs(limit)

    @app.post("/api/collect")
    async def collect(source_id: str | None = None) -> Any:
        if source_id:
            if source_id not in ingestion.sources:
                raise HTTPException(404, "unknown source")
            return await ingestion.run_source(source_id)
        return await ingestion.run_all()

    static_path = Path(__file__).with_name("static") / "index.html"

    @app.get("/", include_in_schema=False)
    def index(request: Request) -> FileResponse:
        return FileResponse(static_path)

    return app
