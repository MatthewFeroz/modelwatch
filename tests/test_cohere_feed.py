from datetime import datetime, timezone

from modelwatch.collectors.changelog import parse_release_page
from modelwatch.domain import SourceSpec


def item(date: str, title: str, content: str) -> str:
    return f"""
    <item><title><![CDATA[{title}]]></title><link>https://example.test/{date[5:7]}</link>
    <pubDate>{date} 00:00:00 GMT</pubDate><description>Details.</description>
    <content:encoded><![CDATA[{content}]]></content:encoded></item>
    """


def test_feed_separates_releases_retirements_and_replacements():
    source = SourceSpec("test", "cohere", "Test", "changelog", "https://example.test/feed", "cohere")
    xml = f"""<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
    {item("Wed, 16 Dec 2026", "Announcing Parse 5.1", "<p>Move from <code>parse-v5.0</code> to <code>parse-v5.1</code>.</p>")}
    {item("Thu, 27 Aug 2026", "Meet Cohere Parse", "<p>Model ID: <code>parse-v5.0</code></p>")}
    {item("Sat, 04 Apr 2026", "Retirement of Embed v2.0", "<li><code>embed-old-v2.0</code></li><p>We recommend <code>embed-v4.0</code></p>")}
    {item("Tue, 11 Jun 2024", "Force JSON output", "<p>Works with <code>command-nightly</code></p>")}
    </channel></rss>"""

    rows = parse_release_page(xml, source, datetime(2026, 12, 24, tzinfo=timezone.utc))

    assert {(row.model_id, row.kind, row.lifecycle, row.released_at.date().isoformat()) for row in rows} == {
        ("embed-old-v2.0", "lifecycle", "retired", "2026-04-04"),
        ("parse-v5.0", "release", "active", "2026-08-27"),
        ("parse-v5.1", "release", "active", "2026-12-16"),
    }
