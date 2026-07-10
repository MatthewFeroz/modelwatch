from __future__ import annotations

import argparse
import asyncio
import json

import uvicorn

from modelwatch.collectors.registry import all_sources
from modelwatch.config import Settings
from modelwatch.db import Database
from modelwatch.ingest import IngestionService


def _components() -> tuple[Settings, Database, IngestionService]:
    settings = Settings.from_env()
    database = Database(settings.database_path)
    database.initialize()
    database.sync_sources(all_sources())
    return settings, database, IngestionService(database, settings)


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor authoritative sources for new AI model releases")
    subparsers = parser.add_subparsers(dest="command", required=True)
    serve = subparsers.add_parser("serve", help="run API, dashboard, and poll scheduler")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    collect = subparsers.add_parser("collect", help="poll sources once")
    collect.add_argument("--source")
    subparsers.add_parser("init", help="initialize the database")
    args = parser.parse_args()

    if args.command == "serve":
        uvicorn.run("modelwatch.api:create_app", factory=True, host=args.host, port=args.port, reload=False)
        return
    _, _, service = _components()
    if args.command == "init":
        print("ModelWatch database initialized")
        return
    result = asyncio.run(service.run_source(args.source)) if args.source else asyncio.run(service.run_all())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
