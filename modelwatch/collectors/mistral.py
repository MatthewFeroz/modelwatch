from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Iterator

from bs4 import BeautifulSoup

from modelwatch.collectors.changelog import MODEL_PATTERNS
from modelwatch.domain import Candidate, SourceSpec, normalize_model_id, utcnow


ENTRY_URL = "https://docs.mistral.ai/resources/release-notes/"
NEXT_CHUNK = re.compile(r"self\.__next_f\.push\((\[1,.*\])\)", re.S)
INLINE_CODE = 16
NOT_MODELS = {"mistral-common"}


def _entries(html: str) -> list[dict[str, Any]]:
    scripts = (script.string or "" for script in BeautifulSoup(html, "html.parser").find_all("script"))
    chunks = (NEXT_CHUNK.fullmatch(script.strip()) for script in scripts)
    data = "".join(json.loads(chunk.group(1))[1] for chunk in chunks if chunk)
    decoder = json.JSONDecoder()
    entries: dict[str, dict[str, Any]] = {}
    for match in re.finditer(r'\{"id":\d+,"title":', data):
        entry, _ = decoder.raw_decode(data, match.start())
        if entry.get("date") and entry.get("content"):
            entries[entry["slug"]] = entry
    return sorted(entries.values(), key=lambda entry: entry["date"])


def _text_nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    if node.get("type") == "text":
        yield node
    for child in node.get("children") or []:
        yield from _text_nodes(child)


def parse_mistral_release_notes(html: str, source: SourceSpec, observed_at: datetime | None = None) -> list[Candidate]:
    observed_at = observed_at or utcnow()
    candidates: dict[tuple[str, str], Candidate] = {}
    for entry in _entries(html):
        if "Models" not in {tag["name"] for tag in entry["tags"]}:
            continue
        nodes = list(_text_nodes(entry["content"]["root"]))
        names = [node["text"] for node in nodes if node["format"] & INLINE_CODE]
        if entry["type"]["name"] == "Deprecation":
            kind, lifecycle = "lifecycle", "deprecated"
            names = re.findall(r"\(([^()\s]+)\)", entry["title"])
        elif entry["type"]["name"] == "What's new":
            kind, lifecycle = "release", "active"
        else:
            continue
        excerpt = " ".join([entry["title"], *(node["text"].strip() for node in nodes)])[:4000]
        for name in names:
            model_id = normalize_model_id(name)
            if not MODEL_PATTERNS["mistral"].fullmatch(model_id) or model_id in NOT_MODELS:
                continue
            if model_id.endswith("-latest") or f"{name} alias" in excerpt:
                continue
            candidates.setdefault(
                (model_id, kind),
                Candidate(
                    provider=source.provider,
                    model_id=model_id,
                    source_id=source.id,
                    source_url=ENTRY_URL + entry["slug"],
                    kind=kind,
                    observed_at=observed_at,
                    released_at=datetime.fromisoformat(entry["date"][:10]).replace(tzinfo=timezone.utc),
                    lifecycle=lifecycle,
                    excerpt=excerpt,
                    raw={"token": name, "title": entry["title"], "slug": entry["slug"]},
                ),
            )
    return list(candidates.values())
