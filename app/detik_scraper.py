import threading
import time
from typing import Final
from urllib.parse import urlparse

import requests as _requests
from bs4 import BeautifulSoup as _BeautifulSoup
from bs4.element import Tag

from .models import Articles as _Articles
from .models import Sources as _Sources

__all__: Final[list[str]] = ["DetikScraperError", "get_detik_articles"]

DETIK_HOMEPAGE_URL: Final = "https://www.detik.com/"
REQUEST_TIMEOUT: Final = (3.05, 12)
CACHE_TTL_SECONDS: Final = 120
MAX_ARTICLES: Final = 24
MAX_ARTICLE_CARDS_TO_PARSE: Final = 200
_cache_lock: Final = threading.Lock()
_cached_articles: list[_Articles] | None = None
_cached_at: float = 0.0


class DetikScraperError(RuntimeError):
    """Raised when the public Detik homepage cannot be read."""


def _is_detik_url(url: str) -> bool:
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        hostname == "detik.com" or hostname.endswith(".detik.com")
    )


def _article_from_card(card: Tag) -> _Articles | None:
    heading = card.select_one("h1, h2, h3, .media__title")
    link = card.select_one("a.media__link[href]") or card.select_one("a[href]")
    if not heading or not link:
        return None

    title = heading.get_text(" ", strip=True)
    url = link.get("href", "").strip()
    if not title or not _is_detik_url(url):
        return None

    published_tag = card.select_one("time[datetime], span[title]")
    published_at = ""
    if published_tag:
        published_at = (
            published_tag.get("datetime") or published_tag.get("title") or ""
        )

    return _Articles(
        source=_Sources(
            name="detikcom",
            description="",
            url="https://www.detik.com/",
            identifier="detikcom",
        ),
        author="Redaksi",
        title=title,
        description="",
        url=url,
        urlToImage="",
        publishedAt=published_at,
    )


def get_detik_articles() -> list[_Articles]:
    global _cached_articles, _cached_at

    now = time.monotonic()
    with _cache_lock:
        if _cached_articles is not None and now - _cached_at < CACHE_TTL_SECONDS:
            return list(_cached_articles)

    try:
        response = _requests.get(
            DETIK_HOMEPAGE_URL,
            headers={"User-Agent": "NewsHub/1.0"},
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
        )
        response.raise_for_status()
    except _requests.RequestException as exc:
        raise DetikScraperError(
            "Homepage detik.com tidak dapat diakses saat ini. Silakan coba lagi nanti."
        ) from exc

    if response.status_code != 200:
        raise DetikScraperError(
            "Homepage detik.com mengalihkan permintaan; pengalihan tidak diikuti."
        )

    if not _is_detik_url(response.url):
        raise DetikScraperError(
            "Homepage detik.com mengarahkan permintaan ke domain yang tidak dikenal."
        )

    soup = _BeautifulSoup(response.content, "html.parser")
    articles = []
    seen_urls = set()
    for card in soup.find_all("article", limit=MAX_ARTICLE_CARDS_TO_PARSE):
        article = _article_from_card(card)
        if article and article.url not in seen_urls:
            articles.append(article)
            seen_urls.add(article.url)
        if len(articles) == MAX_ARTICLES:
            break

    if not articles:
        raise DetikScraperError(
            "Format headline homepage detik.com berubah atau berita tidak tersedia."
        )

    with _cache_lock:
        _cached_articles = articles
        _cached_at = time.monotonic()
    return list(articles)
