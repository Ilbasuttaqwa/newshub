import hashlib
import json

import requests
from flask import current_app

from ..extensions import cache
from ..models import Articles, Sources
from .http import SafeHTTPError, safe_get

NEWS_API_BASE_URL = "https://newsapi.org/v2"
NEWS_API_ERRORS = {
    "apiKeyDisabled": "API key NewsAPI dinonaktifkan. Periksa pengaturan akun Anda.",
    "apiKeyExhausted": "Kuota NewsAPI habis. Periksa paket atau kuota akun Anda.",
    "apiKeyInvalid": "API key NewsAPI tidak valid. Periksa nilai NEWS_API_KEY.",
    "apiKeyMissing": "API key NewsAPI belum diatur pada berkas .env.",
    "rateLimited": "Batas permintaan NewsAPI tercapai. Coba lagi beberapa saat nanti.",
}


class NewsAPIError(RuntimeError):
    """Raised when NewsAPI cannot provide a valid response."""


def _request(endpoint, *, response_key, **params):
    api_key = current_app.config.get("NEWS_API_KEY", "").strip()
    if current_app.config.get("APP_ENV") == "production" and not current_app.config.get(
        "NEWS_API_PRODUCTION_ALLOWED"
    ):
        raise NewsAPIError(
            "NewsAPI dinonaktifkan di production sampai paket produksinya disetujui."
        )
    if not api_key:
        raise NewsAPIError(
            "NewsAPI belum dikonfigurasi. Isi NEWS_API_KEY pada berkas .env."
        )

    cache_material = json.dumps(
        [endpoint, response_key, sorted(params.items()), api_key],
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    cache_key = f"newsapi:{hashlib.sha256(cache_material).hexdigest()}"
    cached = cache.get(cache_key)
    if cached is not None:
        return list(cached)

    try:
        response = safe_get(
            f"{NEWS_API_BASE_URL}/{endpoint}",
            allowed_hosts={"newsapi.org"},
            params=params,
            headers={"X-Api-Key": api_key},
        )
        response.raise_for_status()
        payload = response.json()
    except (SafeHTTPError, requests.RequestException) as error:
        raise NewsAPIError(
            "Layanan berita tidak dapat dihubungi. Silakan coba beberapa saat lagi."
        ) from error
    except (UnicodeDecodeError, ValueError) as error:
        raise NewsAPIError(
            "Layanan berita mengirim respons yang tidak valid."
        ) from error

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

    cache.set(
        cache_key,
        results,
        timeout=current_app.config["NEWS_API_CACHE_TTL"],
    )
    return list(results)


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
