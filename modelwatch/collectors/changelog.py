from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup, Tag

from modelwatch.domain import Candidate, SourceSpec, normalize_model_id, utcnow


MODEL_PATTERNS = {
    "openai": re.compile(r"^(?:gpt|o\d|codex|dall-e|tts|whisper|text-embedding|text-moderation|omni-moderation|computer-use|sora|chatgpt-image|gpt-image)[a-z0-9._:+-]*$", re.I),
    "anthropic": re.compile(r"^claude-[a-z0-9._:+-]+$", re.I),
    "google": re.compile(r"^(?:gemini|gemma|imagen|veo|lyria|embedding|text-embedding|aqa)[a-z0-9._:+-]*$", re.I),
    "mistral": re.compile(r"^(?:mistral|ministral|mixtral|pixtral|codestral|devstral|magistral|voxtral|leanstral|labs-|open-mistral|open-mixtral)[a-z0-9._:+-]*$", re.I),
    "cohere": re.compile(r"^(?:command|embed|rerank|parse|c4ai|aya|north|cohere)[a-z0-9._:+-]*$", re.I),
}

RELEASE_WORDS = re.compile(r"\b(releas(?:e|ed|ing)|launch(?:ed|ing)?|introduc(?:e|ed|ing)|now available|general availability|ga)\b", re.I)
LIFECYCLE_WORDS = re.compile(r"\b(deprecat(?:e|ed|ion)|retir(?:e|ed|ement)|shut(?:ting)? down|removed?|no longer available)\b", re.I)
DATE_PATTERNS = (
    "%B %d, %Y",
    "%b %d, %Y",
    "%Y-%m-%d",
    "%B %d %Y",
)

ENTRY_DAY = re.compile(r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{1,2})\b(?!,?\s+\d{4})", re.I)
MONTH_HEADING = re.compile(r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*,?\s+(\d{4})$", re.I)


def _date_from_context(texts: list[str], now: datetime) -> datetime | None:
    for text in texts:
        compact = " ".join(text.split()).strip("# ")
        for pattern in DATE_PATTERNS:
            try:
                parsed = datetime.strptime(compact, pattern)
                return parsed.replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        match = re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+(\d{1,2})(?:st|nd|rd|th)?\b", compact, re.I)
        if match:
            abbreviated = {"jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"}
            month_format = "%b" if match.group(1).lower() in abbreviated else "%B"
            month_value = "Sep" if match.group(1).lower() == "sept" else match.group(1)
            parsed = datetime.strptime(f"{month_value} {match.group(2)} {now.year}", f"{month_format} %d %Y").replace(tzinfo=timezone.utc)
            if parsed > now.replace(hour=23, minute=59, second=59) and parsed.month > now.month:
                parsed = parsed.replace(year=now.year - 1)
            return parsed
    return None


def _stage(context: str, model_id: str) -> str | None:
    value = f"{context} {model_id}".lower()
    model_lower = model_id.lower()
    if "preview" in model_lower:
        return "preview"
    if "experimental" in model_lower or "-exp" in model_lower:
        return "experimental"
    if "beta" in model_lower:
        return "beta"
    if re.search(r"\b(general availability|generally available|ga)\b", value):
        return "ga"
    return None


def _context_for(code: Tag) -> tuple[str, str, list[str]]:
    block = code.find_parent(["li", "p", "tr", "dd", "article", "section"]) or code.parent
    block_text = " ".join(block.get_text(" ", strip=True).split()) if block else code.get_text(" ", strip=True)
    headings = []
    for heading in code.find_all_previous(["h2", "h3", "h4"], limit=4):
        headings.append(" ".join(heading.get_text(" ", strip=True).split()))
    local_dates: list[str] = []
    for ancestor in code.parents:
        if not isinstance(ancestor, Tag):
            continue
        ancestor_id = ancestor.get("id", "")
        exact_id_date = re.match(r"date-(\d{4}-\d{2}-\d{2})", ancestor_id)
        if exact_id_date:
            local_dates.insert(0, exact_id_date.group(1))
            break
        text = " ".join(ancestor.get_text(" ", strip=True).split())
        if len(text) <= 1800 and re.match(r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}\b", text, re.I):
            local_dates.append(text.split(" Feature ", 1)[0][:80])
        if len(local_dates) >= 2:
            break
    date_anchor = code.find_previous("a", href=re.compile(r"^#\d{4}-\d{2}-\d{2}"))
    if date_anchor:
        local_dates.insert(0, date_anchor.get("href", "").lstrip("#")[:10])
    context = " | ".join([*headings, block_text])
    return context[:4000], block_text[:4000], [*local_dates, *headings]


def _dated_entry(node: Tag) -> tuple[Tag, datetime] | None:
    for ancestor in node.parents:
        day = ENTRY_DAY.match(" ".join(ancestor.get_text(" ", strip=True).split()))
        if not day:
            continue
        for heading in ancestor.find_all_previous(["h2", "h3", "h4"]):
            month = MONTH_HEADING.match(" ".join(heading.get_text(" ", strip=True).split()))
            if not month:
                continue
            if month.group(1).lower() == day.group(1).lower():
                value = datetime.strptime(f"{day.group(1)} {day.group(2)} {month.group(2)}", "%b %d %Y")
                return ancestor, value.replace(tzinfo=timezone.utc)
            return None
        return None
    return None


def _tagged_releases(soup: BeautifulSoup, source: SourceSpec, observed_at: datetime) -> list[Candidate]:
    first: dict[str, Candidate] = {}
    for label in soup.select('[class*="Badge"]'):
        if label.get_text(strip=True).lower() != "feature" or not label.parent:
            continue
        dated = _dated_entry(label)
        if not dated:
            continue
        entry, released_at = dated
        context = " ".join(entry.get_text(" ", strip=True).split())[:4000]
        for tag in label.parent.select('[class*="Badge"]'):
            token = tag.get_text(strip=True)
            model_id = normalize_model_id(token)
            if not MODEL_PATTERNS[source.parser].fullmatch(model_id) or model_id.endswith("-latest"):
                continue
            if model_id in first and first[model_id].released_at <= released_at:
                continue
            first[model_id] = Candidate(
                provider=source.provider,
                model_id=model_id,
                source_id=source.id,
                source_url=source.url,
                kind="release",
                observed_at=observed_at,
                released_at=released_at,
                stage=_stage("", model_id),
                excerpt=context,
                raw={"token": token, "context": context},
            )
    return list(first.values())


def _heading_date_map(soup: BeautifulSoup, now: datetime) -> dict[int, datetime]:
    """Resolve descending yearless changelog headings without assigning future dates."""
    result: dict[int, datetime] = {}
    year = now.year
    previous: datetime | None = None
    month_day = re.compile(r"^(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:st|nd|rd|th)?$", re.I)
    for heading in soup.find_all(["h2", "h3", "h4"]):
        text = " ".join(heading.get_text(" ", strip=True).split()).strip("# ")
        explicit = _date_from_context([text], now)
        match = month_day.match(text)
        if match and not re.search(r"\b\d{4}\b", text):
            candidate = datetime.strptime(f"{match.group(1)} {match.group(2)} {year}", "%B %d %Y").replace(tzinfo=timezone.utc)
            if previous and candidate > previous:
                year -= 1
                candidate = candidate.replace(year=year)
            explicit = candidate
        if explicit:
            previous = explicit
            year = explicit.year
            result[id(heading)] = explicit
    return result


def _alias_target(model_id: str, context: str) -> str | None:
    escaped = re.escape(model_id)
    match = re.search(rf"{escaped}\s+(?:alias\s+)?(?:now\s+)?(?:points?|routes?|switch(?:ed|es)?)\s+(?:requests\s+)?(?:to\s+)?[`'\"]?([a-z0-9][a-z0-9._:+-]+)", context, re.I)
    return normalize_model_id(match.group(1)) if match else None


def parse_release_page(html: str, source: SourceSpec, observed_at: datetime | None = None) -> list[Candidate]:
    if source.parser == "cohere":
        return parse_cohere_feed(html, source, observed_at)
    observed_at = observed_at or utcnow()
    pattern = MODEL_PATTERNS[source.parser]
    soup = BeautifulSoup(html, "html.parser")
    for unwanted in soup(["script", "style", "svg", "nav", "footer"]):
        unwanted.decompose()

    heading_dates = _heading_date_map(soup, observed_at)
    candidates: list[Candidate] = []
    seen: set[tuple[str, str, str | None]] = set()
    for code in soup.find_all("code"):
        raw_token = " ".join(code.get_text(" ", strip=True).split())
        if not raw_token or len(raw_token) > 160 or any(char.isspace() for char in raw_token):
            continue
        model_id = normalize_model_id(raw_token)
        if not pattern.fullmatch(model_id):
            continue
        context, block_text, date_context = _context_for(code)
        lifecycle_matches = list(LIFECYCLE_WORDS.finditer(block_text))
        release_matches = list(RELEASE_WORDS.finditer(block_text))
        model_position = block_text.lower().find(model_id.lower())
        recommendation = re.search(r"\b(recommend|instead|replacement|migrate|upgrade|use)\b", block_text, re.I)
        if recommendation and model_position > recommendation.start():
            lifecycle_matches = []
        preceding_lifecycle = max((match.start() for match in lifecycle_matches if match.start() <= model_position), default=-1)
        preceding_release = max((match.start() for match in release_matches if match.start() <= model_position), default=-1)
        lifecycle_match = lifecycle_matches[0] if lifecycle_matches else None
        release_match = release_matches[0] if release_matches else RELEASE_WORDS.search(context)
        if preceding_release > preceding_lifecycle:
            lifecycle_match = None
        elif preceding_lifecycle > preceding_release:
            release_match = None
        alias_target = _alias_target(model_id, block_text)
        if alias_target and not pattern.fullmatch(alias_target):
            alias_target = None
        is_alias = model_id.endswith("-latest") or model_id.endswith(":latest") or alias_target is not None
        if is_alias:
            kind = "alias"
            lifecycle = "active"
        elif lifecycle_match:
            kind = "lifecycle"
            lifecycle = "retired" if re.search(r"retir|shut|removed|no longer", lifecycle_match.group(0), re.I) else "deprecated"
        elif release_match:
            kind = "release"
            lifecycle = "active"
        else:
            continue
        dated_entry = _dated_entry(code)
        released_at = dated_entry[1] if dated_entry else _date_from_context(date_context, observed_at)
        if released_at is None:
            for heading in code.find_all_previous(["h2", "h3", "h4"], limit=4):
                if id(heading) in heading_dates:
                    released_at = heading_dates[id(heading)]
                    break
        stage = _stage(context, model_id)
        key = (model_id, kind, released_at.date().isoformat() if released_at else None)
        if key in seen:
            continue
        seen.add(key)
        candidates.append(
            Candidate(
                provider=source.provider,
                model_id=model_id,
                source_id=source.id,
                source_url=source.url,
                kind=kind,
                observed_at=observed_at,
                released_at=released_at,
                lifecycle=lifecycle,
                stage=stage,
                alias_target=alias_target,
                excerpt=context,
                raw={"token": raw_token, "context": context},
            )
        )
    for candidate in _tagged_releases(soup, source, observed_at):
        key = (candidate.model_id, candidate.kind, candidate.released_at.date().isoformat())
        if key not in seen:
            seen.add(key)
            candidates.append(candidate)
    return candidates


FEED_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
FEED_RELEASE = re.compile(r"\b(announc(?:e|ing)|releases|meet|is here)\b", re.I)
FEED_RETIREMENT = re.compile(r"\b(deprecat|retire)", re.I)
FEED_REPLACEMENTS = re.compile(r"\b(recommend|replacements)\b", re.I)


def parse_cohere_feed(xml: str, source: SourceSpec, observed_at: datetime | None = None) -> list[Candidate]:
    observed_at = observed_at or utcnow()
    items = [(parsedate_to_datetime(item.findtext("pubDate")), item) for item in ET.fromstring(xml).iter("item")]
    candidates: dict[tuple[str, str], Candidate] = {}
    for published, item in sorted(items, key=lambda pair: pair[0]):
        title = item.findtext("title", "").strip()
        content = item.findtext(FEED_CONTENT, "")
        if FEED_RETIREMENT.search(title):
            kind = "lifecycle"
            lifecycle = "deprecated" if "deprecat" in title.lower() else "retired"
            content = FEED_REPLACEMENTS.split(content)[0]
        elif FEED_RELEASE.search(f"{title} {item.findtext('description', '')}"):
            kind, lifecycle = "release", "active"
        else:
            continue
        soup = BeautifulSoup(content, "html.parser")
        excerpt = " ".join(f"{title} {soup.get_text(' ', strip=True)}".split())[:4000]
        for code in soup.find_all("code"):
            token = code.get_text(strip=True)
            model_id = normalize_model_id(token)
            if not MODEL_PATTERNS["cohere"].fullmatch(model_id):
                continue
            candidates.setdefault(
                (model_id, kind),
                Candidate(
                    provider=source.provider,
                    model_id=model_id,
                    source_id=source.id,
                    source_url=item.findtext("link") or source.url,
                    kind=kind,
                    observed_at=observed_at,
                    released_at=published.astimezone(timezone.utc),
                    lifecycle=lifecycle,
                    excerpt=excerpt,
                    raw={"token": token, "title": title},
                ),
            )
    return list(candidates.values())


def content_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()
