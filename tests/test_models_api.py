from modelwatch.collectors.models_api import parse_models_payload
from modelwatch.domain import SourceSpec


def test_huggingface_official_org_payload():
    source = SourceSpec("meta-hf", "meta", "Meta", "models_api", "https://example.test", "hf_api")
    [row] = parse_models_payload(
        [{"id": "meta-llama/Llama-4-Test", "createdAt": "2026-01-02T03:04:05.000Z", "pipeline_tag": "text-generation"}],
        source,
    )
    assert row.model_id == "llama-4-test"
    assert row.released_at.isoformat() == "2026-01-02T03:04:05+00:00"


def test_latest_inventory_item_is_an_alias_not_a_model():
    source = SourceSpec("google-api", "google", "Google", "models_api", "https://example.test", "google_api")
    [row] = parse_models_payload({"models": [{"name": "models/gemini-flash-latest"}]}, source)
    assert row.kind == "alias"

