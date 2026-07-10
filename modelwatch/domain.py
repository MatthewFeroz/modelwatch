from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal


ObservationKind = Literal["inventory", "release", "lifecycle", "alias"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if value else None


def normalize_model_id(value: str) -> str:
    value = value.strip().strip("`'\".,;:()[]{}")
    value = re.sub(r"^models/", "", value, flags=re.IGNORECASE)
    return value.lower()


@dataclass(frozen=True, slots=True)
class Candidate:
    provider: str
    model_id: str
    source_id: str
    source_url: str
    kind: ObservationKind = "inventory"
    display_name: str | None = None
    observed_at: datetime = field(default_factory=utcnow)
    released_at: datetime | None = None
    lifecycle: str = "active"
    stage: str | None = None
    alias_target: str | None = None
    excerpt: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def normalized_id(self) -> str:
        return normalize_model_id(self.model_id)

    @property
    def evidence_hash(self) -> str:
        material = {
            "provider": self.provider.lower(),
            "model_id": self.normalized_id,
            "source_id": self.source_id,
            "kind": self.kind,
            "released_at": iso(self.released_at),
            "lifecycle": self.lifecycle,
            "stage": self.stage,
            "alias_target": normalize_model_id(self.alias_target) if self.alias_target else None,
            "excerpt": self.excerpt,
        }
        return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()

    def raw_json(self) -> str:
        return json.dumps(self.raw or asdict(self), sort_keys=True, default=iso)


@dataclass(frozen=True, slots=True)
class SourceSpec:
    id: str
    provider: str
    name: str
    kind: Literal["changelog", "models_api"]
    url: str
    parser: str
    credential_env: str | None = None
    auth: Literal["none", "bearer", "query_key"] = "none"


@dataclass(slots=True)
class CollectionResult:
    candidates: list[Candidate]
    etag: str | None = None
    last_modified: str | None = None
    content_hash: str | None = None
    not_modified: bool = False

