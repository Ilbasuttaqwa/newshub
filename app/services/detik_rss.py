import hashlib
import html
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Final
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup
from flask import current_app

from ..extensions import cache
from ..models import Articles, Sources
from .http import HTTPResponse, SafeHTTPError, safe_get

__all__: Final[list[str]] = ["DetikScraperError", "get_detik_articles"]

MAX_ARTICLES: Final = 24
MAX_SUMMARY_CHARS: Final = 300
STALE_CACHE_TTL_SECONDS: Final = 24 * 60 * 60
REFRESH_INTERVAL_SECONDS: Final = 15 * 60
DETIK_ALLOWED_HOSTS: Final = {"news.detik.com"}
DETIK_HOMEPAGE_URL: Final = "https://news.detik.com/"


class DetikScraperError(RuntimeError):
    """Raised when the official Detik RSS feed cannot safely be read."""


def _cache_keys(feed_url: str) -> dict[str, str]:
    feed_hash = hashlib.sha256(feed_url.encode("utf-8")).hexdigest()
    prefix = f"detik:rss:{feed_hash}"
    return {
        "articles": f"{prefix}:articles",
        "etag": f"{prefix}:etag",
        "last_modified": f"{prefix}:last-modified",
        "fresh": f"{prefix}:fresh",
        "attempt": f"{prefix}:attempt",
    }


def _text_for(item: ElementTree.Element, *names: str) -> str:
    for element in item.iter():
        local_name = element.tag.rsplit("}", 1)[-1].lower()
        if local_name in names and element.text:
            return element.text.strip()
    return ""


def _clean_summary(markup: str) -> str:
    soup = BeautifulSoup(html.unescape(markup), "html.parser")
    for element in soup(["script", "style", "noscript"]):
        element.decompose()
    text = " ".join(soup.get_text(" ", strip=True).split())
    if len(text) > MAX_SUMMARY_CHARS:
        return f"{text[: MAX_SUMMARY_CHARS - 3].rstrip()}..."
    return text


def _published_at(value: str) -> str:
    if not value:
        return ""
    try:
        return parsedate_to_datetime(value).isoformat()
    except (TypeError, ValueError, OverflowError):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).isoformat()
        except ValueError:
            return ""


def _article_url(value: str, feed_url: str) -> str:
    url = urljoin(feed_url, value.strip())
    parsed = urlsplit(url)
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if (
        parsed.scheme != "https"
        or (not hostname.endswith(".detik.com") and hostname != "detik.com")
        or parsed.username is not None
        or parsed.password is not None
    ):
        return ""
    return url


def _parse_feed(content: bytes, feed_url: str) -> list[Articles]:
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as error:
        raise DetikScraperError(
            "RSS Detik mengirim format yang tidak valid."
        ) from error

    articles = []
    seen_urls = set()
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1].lower() != "item":
            continue
        title = _text_for(item, "title")
        url = _article_url(_text_for(item, "link"), feed_url)
        if not title or not url or url in seen_urls:
            continue

        articles.append(
            Articles(
                source=Sources(
                    name="detikcom",
                    description="",
                    url=DETIK_HOMEPAGE_URL,
                    identifier="detikcom",
                ),
                author=_text_for(item, "creator", "author") or "Redaksi",
                title=title[:500],
                description=_clean_summary(_text_for(item, "description")),
                url=url,
                urlToImage="",
                publishedAt=_published_at(_text_for(item, "pubdate", "published")),
            )
        )
        seen_urls.add(url)
        if len(articles) == MAX_ARTICLES:
            break
    return articles


def _request_headers(keys: dict[str, str]) -> dict[str, str]:
    headers = {"Accept": "application/rss+xml, application/xml, text/xml"}
    etag = cache.get(keys["etag"])
    last_modified = cache.get(keys["last_modified"])
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    return headers


def _request_feed(feed_url: str, headers: dict[str, str]) -> HTTPResponse:
    try:
        return safe_get(
            feed_url,
            allowed_hosts=DETIK_ALLOWED_HOSTS,
            headers=headers,
            aggregator=True,
        )
    except SafeHTTPError as error:
        raise DetikScraperError(
            "RSS Detik tidak dapat diakses melalui koneksi yang diizinkan."
        ) from error


def get_detik_articles() -> list[Articles]:
    if not current_app.config.get("DETIK_FEED_ENABLED"):
        raise DetikScraperError(
            "RSS Detik dinonaktifkan sampai pemilik mengaktifkannya."
        )
    if not current_app.config.get("DETIK_PERMISSION_VERIFIED"):
        raise DetikScraperError("Izin penggunaan RSS Detik belum diverifikasi.")

    feed_url = current_app.config["DETIK_RSS_URL"]
    keys = _cache_keys(feed_url)
    cached_articles = cache.get(keys["articles"])
    if cache.get(keys["fresh"]):
        return list(cached_articles or [])
    if cache.get(keys["attempt"]):
        if cached_articles is not None:
            return list(cached_articles)
        raise DetikScraperError(
            "RSS Detik baru dicoba; tunggu interval minimal 15 menit sebelum mencoba lagi."
        )

    cache.set(keys["attempt"], True, timeout=REFRESH_INTERVAL_SECONDS)
    response = _request_feed(feed_url, _request_headers(keys))
    if response.status_code == 304:
        if cached_articles is None:
            raise DetikScraperError(
                "RSS Detik mengirim 304 tanpa data cache sebelumnya."
            )
        articles = cached_articles
    else:
        try:
            response.raise_for_status()
        except requests.RequestException as error:
            raise DetikScraperError(
                "RSS Detik mengembalikan respons yang tidak berhasil."
            ) from error
        articles = _parse_feed(response.content, feed_url)
        if response.headers.get("ETag"):
            cache.set(
                keys["etag"],
                response.headers["ETag"],
                timeout=STALE_CACHE_TTL_SECONDS,
            )
        if response.headers.get("Last-Modified"):
            cache.set(
                keys["last_modified"],
                response.headers["Last-Modified"],
                timeout=STALE_CACHE_TTL_SECONDS,
            )
        cache.set(keys["articles"], articles, timeout=STALE_CACHE_TTL_SECONDS)

    cache.set(keys["fresh"], True, timeout=REFRESH_INTERVAL_SECONDS)
    return list(articles)
