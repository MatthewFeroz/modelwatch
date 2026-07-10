from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from modelwatch.domain import Candidate, SourceSpec, normalize_model_id, utcnow


def _created(value: Any) -> datetime | None:
    if isinstance(value, (int, float)) and value > 0:
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def _stage(model_id: str) -> str | None:
    lowered = model_id.lower()
    if "preview" in lowered:
        return "preview"
    if "experimental" in lowered or "-exp" in lowered:
        return "experimental"
    if "beta" in lowered:
        return "beta"
    return None


def _items(payload: Any, parser: str) -> list[dict[str, Any]]:
    if parser == "hf_api":
        return payload if isinstance(payload, list) else []
    key = "models" if parser in {"google_api", "cohere_api"} else "data"
    value = payload.get(key, [])
    return value if isinstance(value, list) else []


def parse_models_payload(payload: Any, source: SourceSpec, observed_at: datetime | None = None) -> list[Candidate]:
    observed_at = observed_at or utcnow()
    results: list[Candidate] = []
    for item in _items(payload, source.parser):
        if not isinstance(item, dict):
            continue
        raw_id = item.get("name") if source.parser in {"google_api", "cohere_api"} else item.get("id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            continue
        model_id = normalize_model_id(raw_id)
        if source.parser == "hf_api" and "/" in model_id:
            model_id = model_id.split("/", 1)[1]
        if source.parser == "openai_api" and model_id.startswith("ft:"):
            continue
        archived = bool(item.get("archived") or item.get("is_deprecated"))
        is_alias = model_id.endswith("-latest") or model_id.endswith(":latest")
        kind = "alias" if is_alias else ("lifecycle" if archived else "inventory")
        results.append(
            Candidate(
                provider=source.provider,
                model_id=model_id,
                display_name=item.get("displayName") or item.get("display_name") or (item.get("id") if source.parser == "hf_api" else None),
                source_id=source.id,
                source_url=source.url,
                kind=kind,
                observed_at=observed_at,
                released_at=_created(item.get("created") or item.get("createdAt")),
                lifecycle="retired" if archived else "active",
                stage=_stage(model_id),
                excerpt=f"Model inventory item {model_id}",
                raw=item,
            )
        )
        aliases = item.get("aliases") or []
        if isinstance(aliases, list):
            for alias_value in aliases:
                alias = alias_value.get("id") if isinstance(alias_value, dict) else alias_value
                if isinstance(alias, str) and alias.strip() and normalize_model_id(alias) != model_id:
                    results.append(
                        Candidate(
                            provider=source.provider,
                            model_id=alias,
                            source_id=source.id,
                            source_url=source.url,
                            kind="alias",
                            alias_target=model_id,
                            observed_at=observed_at,
                            excerpt=f"Alias {alias} points to {model_id}",
                            raw={"alias": alias, "target": model_id},
                        )
                    )
    return results
