from datetime import datetime, timedelta, timezone

from modelwatch.db import Database
from modelwatch.domain import Candidate, CollectionResult, SourceSpec


def candidate(model_id: str, source_id: str = "source") -> Candidate:
    return Candidate(
        provider="testlab",
        model_id=model_id,
        source_id=source_id,
        source_url="https://example.test/models",
        observed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_baseline_is_suppressed_then_new_model_enters_outbox(tmp_path):
    database = Database(tmp_path / "test.db")
    database.initialize()
    source = SourceSpec("source", "testlab", "Test", "models_api", "https://example.test/models", "test")
    database.sync_sources([source])

    first = database.ingest("source", [candidate("existing-model")])
    assert first["new_models"] == 1
    assert database.query_events()[0]["status"] == "suppressed"
    database.record_source_success("source", CollectionResult([]), 300)

    second = database.ingest("source", [candidate("new-model")])
    assert second["new_models"] == 1
    assert database.query_events(status="pending")[0]["model_id"] == "new-model"

    duplicate = database.ingest("source", [candidate("new-model")])
    assert duplicate["new_models"] == 0
    assert duplicate["new_events"] == 0


def test_alias_change_does_not_create_model(tmp_path):
    database = Database(tmp_path / "test.db")
    database.initialize()
    source = SourceSpec("source", "testlab", "Test", "models_api", "https://example.test/models", "test")
    database.sync_sources([source])
    database.record_source_success("source", CollectionResult([]), 300)
    alias = Candidate(
        provider="testlab",
        model_id="model-latest",
        alias_target="model-2",
        kind="alias",
        source_id="source",
        source_url="https://example.test/models",
    )
    result = database.ingest("source", [alias])
    assert result["new_models"] == 0
    assert database.query_events(status="pending")[0]["type"] == "alias_changed"


def test_reparsed_historical_evidence_is_idempotent_and_latest_state_wins(tmp_path):
    database = Database(tmp_path / "test.db")
    database.initialize()
    source = SourceSpec("source", "testlab", "Test", "changelog", "https://example.test/changes", "test")
    database.sync_sources([source])
    released = Candidate(
        provider="testlab", model_id="model-1", kind="release", source_id="source",
        source_url=source.url, released_at=datetime(2025, 1, 1, tzinfo=timezone.utc), excerpt="released",
    )
    retired = Candidate(
        provider="testlab", model_id="model-1", kind="lifecycle", lifecycle="retired", source_id="source",
        source_url=source.url, released_at=datetime(2025, 2, 1, tzinfo=timezone.utc), excerpt="retired",
    )
    database.ingest("source", [retired, released])
    assert database.query_models()[0]["lifecycle"] == "retired"
    database.record_source_success("source", CollectionResult([]), 300)
    replay = database.ingest("source", [retired, released])
    assert replay["new_events"] == 0
    assert database.query_events(status="pending") == []


def test_old_changelog_entries_found_after_baseline_are_not_alerts(tmp_path):
    database = Database(tmp_path / "test.db")
    database.initialize()
    source = SourceSpec("source", "testlab", "Test", "changelog", "https://example.test/changes", "test")
    database.sync_sources([source])
    now = datetime.now(timezone.utc)

    def entry(model_id: str, days_ago: int, kind: str = "release", lifecycle: str = "active") -> Candidate:
        return Candidate(
            provider="testlab", model_id=model_id, kind=kind, lifecycle=lifecycle, source_id="source",
            source_url=source.url, released_at=now - timedelta(days=days_ago),
        )

    database.ingest("source", [entry("deprecated-model", 30, "lifecycle", "deprecated")])
    database.record_source_success("source", CollectionResult([]), 300)
    database.ingest("source", [entry("old-model", 90), entry("new-model", 1), entry("deprecated-model", 400)])

    assert [event["model_id"] for event in database.query_events(status="pending")] == ["new-model"]
    lifecycles = {model["model_id"]: model["lifecycle"] for model in database.query_models()}
    assert lifecycles == {"old-model": "active", "new-model": "active", "deprecated-model": "deprecated"}
