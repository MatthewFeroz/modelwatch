import json
from datetime import datetime, timezone

from modelwatch.collectors.mistral import parse_mistral_release_notes
from modelwatch.domain import SourceSpec


def entry(number: int, date: str, kind: str, title: str, *nodes: tuple[str, int], tag: str = "Models") -> str:
    text = [{"type": "text", "text": value, "format": style} for value, style in nodes]
    return json.dumps(
        {
            "id": number, "title": title, "slug": f"entry-{number}", "date": f"{date}T12:00:00.000Z",
            "type": {"name": kind}, "tags": [{"name": tag}],
            "content": {"root": {"type": "root", "children": [{"type": "paragraph", "children": text}]}},
        },
        separators=(",", ":"),
    )


def test_embedded_release_notes_yield_dated_models():
    source = SourceSpec("test", "mistral", "Test", "changelog", "https://example.test/notes", "mistral")
    data = ",".join([
        entry(4, "2026-09-29", "Deprecation", "Deprecation notice: Old (mistral-old-1)", ("mistral-new-2", 16)),
        entry(3, "2026-08-31", "What's new", "Studio update", ("mistral-plugin", 16), tag="Studio"),
        entry(2, "2026-07-16", "What's new", "New 2 released", ("mistral-new-2", 16), (" replaces ", 0), ("mistral-old-1", 16)),
        entry(1, "2025-12-02", "What's new", "Old 1 released", ("mistral-old-1", 16), ("mistral-latest", 16)),
    ])
    half = len(data) // 2
    html = "".join(f"<script>self.__next_f.push({json.dumps([1, part])})</script>" for part in (data[:half], data[half:]))

    rows = parse_mistral_release_notes(html, source, datetime(2026, 12, 24, tzinfo=timezone.utc))

    assert {(row.model_id, row.kind, row.released_at.date().isoformat()) for row in rows} == {
        ("mistral-old-1", "release", "2025-12-02"),
        ("mistral-new-2", "release", "2026-07-16"),
        ("mistral-old-1", "lifecycle", "2026-09-29"),
    }
