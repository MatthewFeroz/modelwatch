# ModelWatch

ModelWatch polls authoritative AI-provider sources, detects newly appearing
model IDs, preserves source evidence, and exposes normalized data through an
HTTP API and dashboard. The first successful poll of every source is a silent
baseline; later discoveries enter a transactional outbox ready for Slack,
Discord, email, or any other delivery worker.

## Run locally

Requires Python 3.12 or newer.

```powershell
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
python -m modelwatch collect
python -m modelwatch serve --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. Environment variables in `.env` are loaded by
Uvicorn's installed dotenv support only when explicitly supplied; in
PowerShell, set them in the shell or use Docker Compose. Changelog and official
Hugging Face organization sources need no credentials. Provider model-list
APIs activate when their corresponding key is set.

Useful commands:

```powershell
python -m modelwatch collect
python -m modelwatch collect --source google-changelog
python -m pytest
```

## Data flow

1. Public release notes and authenticated model catalogs are polled in parallel.
2. Provider-specific parsers emit normalized observations with timestamps,
   excerpts, raw payloads, lifecycle, stage, and alias information.
3. SQLite transactions upsert models and immutable evidence.
4. The first successful source snapshot is suppressed as baseline inventory.
5. A new post-baseline model creates one `model_released` event and one pending
   outbox record. Duplicate announcements only add evidence.
6. `/api/events?status=pending` and the `outbox` table are the stable seams for
   future notification adapters.

## HTTP API

- `GET /api/health` — aggregate ingestion health
- `GET /api/models?provider=openai&limit=100`
- `GET /api/events?status=pending&limit=100`
- `GET /api/sources` — configuration and per-source failure state
- `GET /api/runs` — collector audit log
- `POST /api/collect?source_id=google-changelog` — manual poll
- `GET /docs` — generated OpenAPI explorer

## Deployment

```powershell
docker compose up --build
```

The Compose configuration persists SQLite under the `modelwatch-data` volume.
Run only one application replica with SQLite. Before horizontal scaling, move
the repository layer to PostgreSQL and use a distributed scheduler lease.

### Vercel demo

The repository includes a native `app.py` ASGI entrypoint for Vercel:

```powershell
vercel --prod
```

Vercel Functions provide ephemeral local storage, so this deployment runs with
the background scheduler disabled and stores manual-scan data under `/tmp`.
Use it as a hosted product demo. Durable monitoring should use the Docker
deployment above or replace SQLite with a managed database and trigger scans
through a secured Vercel Cron endpoint.

## Reliability contract

No internet monitor can mathematically guarantee that it will see every model:
providers can publish privately, silently replace aliases, rate-limit clients,
or change pages without notice. ModelWatch makes omissions observable and
reduces them through two independent signals where available: release notes
for intent and model-list APIs for actual availability. A successful HTTP
response that yields zero recognizable models is treated as a collector
failure, not as an empty update. See [coverage.md](docs/coverage.md) for the
current matrix and remaining gaps.
