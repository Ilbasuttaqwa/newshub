import hashlib
import html
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

MAX_ENTRIES_PER_FEED = 100
MAX_TITLE_CHARS = 500
MAX_SUMMARY_CHARS = 300
TRACKING_PARAMETERS = {"fbclid", "gclid", "mc_cid", "mc_eid"}
CATEGORY_ALIASES = {
    "business": "business",
    "economy": "business",
    "entertainment": "entertainment",
    "health": "health",
    "science": "science",
    "sport": "sports",
    "sports": "sports",
    "technology": "technology",
    "tech": "technology",
}


@dataclass(frozen=True)
class FeedEntry:
    title: str
    summary: str
    url: str
    url_hash: str
    author: str
    category: str
    published_at: datetime | None


class FeedParseError(ValueError):
    """Raised when an RSS or Atom response cannot be parsed safely."""


def normalize_article_url(value: str) -> str:
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError as error:
        raise ValueError("Tautan artikel tidak valid.") from error

    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").rstrip(".").lower()
    if (
        scheme not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or (port is not None and port != (443 if scheme == "https" else 80))
    ):
        raise ValueError("Tautan artikel harus menggunakan HTTP(S) yang valid.")

    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
        and key.lower() not in TRACKING_PARAMETERS
    ]
    path = parsed.path.rstrip("/") or "/"
    netloc = f"[{hostname}]" if ":" in hostname else hostname
    return urlunsplit((scheme, netloc, path, urlencode(query, doseq=True), ""))


def _local_name(element: ElementTree.Element) -> str:
    return element.tag.rsplit("}", 1)[-1].lower()


def _first_text(element: ElementTree.Element, *names: str) -> str:
    for child in element:
        if _local_name(child) not in names:
            continue
        if child.attrib.get("href"):
            return child.attrib["href"].strip()
        return " ".join("".join(child.itertext()).split())
    return ""


def _category(item: ElementTree.Element) -> str:
    for child in item:
        if _local_name(child) != "category":
            continue
        value = child.attrib.get("term") or "".join(child.itertext())
        category = CATEGORY_ALIASES.get(value.strip().lower())
        if category:
            return category
    return ""


def _published_at(value: str) -> datetime | None:
    if not value:
        return None
    try:
        result = parsedate_to_datetime(value)
        if result.tzinfo is None:
            return result.replace(tzinfo=timezone.utc)
        return result
    except (TypeError, ValueError, OverflowError):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None


def _clean_summary(value: str) -> str:
    soup = BeautifulSoup(html.unescape(value), "html.parser")
    for element in soup(["script", "style", "noscript"]):
        element.decompose()
    summary = " ".join(soup.get_text(" ", strip=True).split())
    summary = re.sub(r"\s+([,.;:!?])", r"\1", summary)
    if len(summary) > MAX_SUMMARY_CHARS:
        return f"{summary[: MAX_SUMMARY_CHARS - 3].rstrip()}..."
    return summary


def parse_feed(content: bytes) -> list[FeedEntry]:
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as error:
        raise FeedParseError("Feed RSS/Atom memiliki XML yang tidak valid.") from error

    entries = []
    seen_hashes = set()
    for item in root.iter():
        if _local_name(item) not in {"item", "entry"}:
            continue
        title = _first_text(item, "title")
        raw_url = _first_text(item, "link")
        if not raw_url and _local_name(item) == "entry":
            link = next(
                (child for child in item if _local_name(child) == "link"),
                None,
            )
            raw_url = link.attrib.get("href", "") if link is not None else ""
        if not title or not raw_url:
            continue
        try:
            url = normalize_article_url(raw_url)
        except ValueError:
            continue

        url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()
        if url_hash in seen_hashes:
            continue
        summary = _first_text(item, "description", "summary")
        author = _first_text(item, "creator", "author")
        published = _first_text(item, "pubdate", "published", "updated")
        entries.append(
            FeedEntry(
                title=title[:MAX_TITLE_CHARS],
                summary=_clean_summary(summary),
                url=url,
                url_hash=url_hash,
                author=author[:150],
                category=_category(item),
                published_at=_published_at(published),
            )
        )
        seen_hashes.add(url_hash)
        if len(entries) >= MAX_ENTRIES_PER_FEED:
            break
    return entries
