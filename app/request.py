import threading
import time

import requests
from flask import current_app

from .models import Articles, Sources

NEWS_API_BASE_URL = "https://newsapi.org/v2"
REQUEST_TIMEOUT = (3.05, 10)
CACHE_TTL_SECONDS = 120
CACHE_MAX_ENTRIES = 128
NEWS_API_ERRORS = {
    "apiKeyDisabled": "API key NewsAPI dinonaktifkan. Periksa pengaturan akun Anda.",
    "apiKeyExhausted": "Kuota NewsAPI habis. Periksa paket atau kuota akun Anda.",
    "apiKeyInvalid": "API key NewsAPI tidak valid. Periksa nilai NEWS_API_KEY.",
    "apiKeyMissing": "API key NewsAPI belum diatur pada berkas .env.",
    "rateLimited": "Batas permintaan NewsAPI tercapai. Coba lagi beberapa saat nanti.",
}
_response_cache = {}
_cache_lock = threading.Lock()


class NewsAPIError(RuntimeError):
    """Raised when NewsAPI cannot provide a valid response."""


def _request(endpoint, *, response_key, **params):
    api_key = current_app.config.get("NEWS_API_KEY", "").strip()
    if not api_key:
        raise NewsAPIError(
            "NewsAPI belum dikonfigurasi. Isi NEWS_API_KEY pada berkas .env."
        )

    cache_key = (endpoint, response_key, tuple(sorted(params.items())), api_key)
    now = time.monotonic()
    with _cache_lock:
        cached = _response_cache.get(cache_key)
        if cached and now - cached[0] < CACHE_TTL_SECONDS:
            return list(cached[1])
        _response_cache.pop(cache_key, None)

    try:
        response = requests.get(
            f"{NEWS_API_BASE_URL}/{endpoint}",
            params=params,
            headers={"X-Api-Key": api_key},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        raise NewsAPIError(
            "Layanan berita tidak dapat dihubungi. Silakan coba beberapa saat lagi."
        ) from exc
    except ValueError as exc:
        raise NewsAPIError("Layanan berita mengirim respons yang tidak valid.") from exc

    if not isinstance(payload, dict):
        raise NewsAPIError("Layanan berita mengirim format respons yang tidak dikenal.")

    if payload.get("status") != "ok":
        code = payload.get("code")
        message = NEWS_API_ERRORS.get(
            code,
            "NewsAPI menolak permintaan. Periksa API key, parameter, atau batas paket.",
        )
        raise NewsAPIError(message)

    results = payload.get(response_key)
    if not isinstance(results, list):
        raise NewsAPIError("Layanan berita mengirim format respons yang tidak dikenal.")

    with _cache_lock:
        if len(_response_cache) >= CACHE_MAX_ENTRIES:
            oldest_key = min(_response_cache, key=lambda key: _response_cache[key][0])
            _response_cache.pop(oldest_key)
        _response_cache[cache_key] = (time.monotonic(), results)
    return results


def _articles(endpoint, *, response_key="articles", **params):
    return [
        Articles.from_api(item)
        for item in _request(endpoint, response_key=response_key, **params)
    ]


def _indonesian_source_ids(category=None):
    params = {"country": "id"}
    if category:
        params["category"] = category
    sources = _request("top-headlines/sources", response_key="sources", **params)
    return [source["id"] for source in sources if source.get("id")][:20]


def _indonesian_articles(endpoint, *, category=None, **params):
    source_ids = _indonesian_source_ids(category)
    if not source_ids:
        return []
    return _articles(endpoint, sources=",".join(source_ids), **params)


def publishedArticles():
    return _indonesian_articles("everything")


def topHeadlines():
    return _indonesian_articles("top-headlines")


def randomArticles():
    return _indonesian_articles("everything", sortBy="publishedAt")


def _category_articles(category):
    return _indonesian_articles("top-headlines", category=category)


def businessArticles():
    return _category_articles("business")


def techArticles():
    return _category_articles("technology")


def entArticles():
    return _category_articles("entertainment")


def scienceArticles():
    return _category_articles("science")


def sportArticles():
    return _category_articles("sports")


def healthArticles():
    return _category_articles("health")


def get_news_source():
    return process_sources(
        _request("top-headlines/sources", response_key="sources", country="id")
    )


def process_sources(source_list):
    return [
        Sources(
            name=item.get("name") or "Sumber tidak diketahui",
            description=item.get("description") or "",
            url=item.get("url") or "",
            identifier=item.get("id") or "",
        )
        for item in source_list
    ]
