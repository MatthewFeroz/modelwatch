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



def test_openai_entry_tags_and_month_heading_set_model_and_year():
    source = SourceSpec("test", "openai", "Test", "changelog", "https://example.test", "openai")

    def entry(day: str, label: str, tag: str, body: str) -> str:
        return f"""
        <div><div><div class="_Badge_x">{day}</div></div><div>
          <div><div class="_Badge_x"><span>{label}</span></div><div class="_Badge_x">{tag}</div></div>
          <p>{body}</p>
        </div></div>
        """

    html = f"""
    <div><h3>October, 2026</h3>
      {entry("Oct 26", "Feature", "gpt-new-terra", "<h4>Tools</h4>New tools for GPT-New Terra.")}
      {entry("Oct 5", "Feature", "gpt-new-terra", "Released GPT-New Terra.")}
      {entry("Oct 2", "Update", "gpt-untouched", "Updated the docs.")}
    </div>
    <div><h3>December, 2025</h3>
      {entry("Dec 4", "Feature", "gpt-older", "Released <code>gpt-older</code>.")}
    </div>
    """
    rows = parse_release_page(html, source, datetime(2026, 12, 24, tzinfo=timezone.utc))
    assert {(row.model_id, row.kind, row.released_at.date().isoformat()) for row in rows} == {
        ("gpt-new-terra", "release", "2026-10-05"),
        ("gpt-older", "release", "2025-12-04"),
    }


def test_google_markdown_entry_keeps_replacement_model_active():
    source = SourceSpec("test", "google", "Test", "changelog", "https://example.test/changelog.md", "google")
    markdown = """# Release notes
## December 10, 2026 {#12-10-2026}

*   **Omni 1 deprecation**: [`gemini-omni-1`](/docs/omni-1) is
    [deprecated](/docs/deprecations). API requests to `gemini-omni-1` route to
    [`gemini-omni-1-lite`](/docs/omni-1-lite) at new rates.

## September 22, 2026 {#09-22-2026}

*   **New speech models**: Released two models that let you add or remove voices:

    *   **[Speech](/docs/speech) (`gemini-speech`)**: Flagship.
    *   **[Speech Lite](/docs/lite) (`gemini-speech-lite`)**: Faster.
"""
    rows = parse_release_page(markdown, source, datetime(2026, 12, 24, tzinfo=timezone.utc))
    assert {(row.model_id, row.kind, row.lifecycle, row.released_at.date().isoformat()) for row in rows} == {
        ("gemini-omni-1", "lifecycle", "deprecated", "2026-12-10"),
        ("gemini-speech", "release", "active", "2026-09-22"),
        ("gemini-speech-lite", "release", "active", "2026-09-22"),
    }
