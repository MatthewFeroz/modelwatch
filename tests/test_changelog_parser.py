from datetime import datetime, timezone

from modelwatch.collectors.changelog import parse_release_page
from modelwatch.domain import SourceSpec


def test_release_lifecycle_replacement_and_alias_are_separated():
    source = SourceSpec("test", "openai", "Test", "changelog", "https://example.test", "openai")
    html = """
    <main>
      <h2>July 9, 2026</h2>
      <p>Released <code>gpt-new-2026</code>. The <code>gpt-new</code> alias routes requests to <code>gpt-new-2026</code>.</p>
      <h2>July 8, 2026</h2>
      <p><code>gpt-old</code> was deprecated. We recommend using <code>gpt-new-2026</code> instead.</p>
    </main>
    """
    rows = parse_release_page(html, source, datetime(2026, 7, 9, tzinfo=timezone.utc))
    values = {(row.model_id, row.kind, row.alias_target) for row in rows}
    assert ("gpt-new-2026", "release", None) in values
    assert ("gpt-new", "alias", "gpt-new-2026") in values
    assert ("gpt-old", "lifecycle", None) in values
    assert len([row for row in rows if row.model_id == "gpt-new-2026"]) == 1


def test_exact_entry_date_id_wins_over_yearless_navigation():
    source = SourceSpec("test", "mistral", "Test", "changelog", "https://example.test", "mistral")
    html = """
    <h2>June 30</h2>
    <div id="date-2025-07-30"><div><p>We released <code>codestral-2508</code>.</p></div></div>
    """
    [row] = parse_release_page(html, source, datetime(2026, 7, 9, tzinfo=timezone.utc))
    assert row.released_at == datetime(2025, 7, 30, tzinfo=timezone.utc)

