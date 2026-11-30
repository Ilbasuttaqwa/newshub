import unittest
import time
from unittest.mock import Mock, patch

import requests

from app import create_app
from app.detik_scraper import DetikScraperError, get_detik_articles
from app.extensions import cache
from app.models import Articles, Sources
from app.services.detik_rss import _cache_keys


FEED_URL = "https://news.detik.com/rss"
RSS_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:content="http://purl.org/rss/1.0/modules/content/" version="2.0">
  <channel><item>
    <title>Judul Berita Uji</title>
    <link>https://news.detik.com/berita/d-123/contoh-berita</link>
    <description><![CDATA[<p>Ringkasan <strong>singkat</strong> uji.</p>]]></description>
    <pubDate>Sun, 29 Nov 2026 08:30:00 +0700</pubDate>
    <dc:creator xmlns:dc="http://purl.org/dc/elements/1.1/">Reporter</dc:creator>
    <content:encoded><![CDATA[ISI ARTIKEL LENGKAP YANG TIDAK BOLEH DIPAKAI]]></content:encoded>
  </item>
  <item><title>Tautan luar</title><link>https://example.org/story</link></item>
  <item><title>HTTP tidak aman</title><link>http://news.detik.com/story</link></item>
  </channel>
</rss>
"""


def make_response(status=200, *, content=RSS_FEED, headers=None):
    response = Mock()
    response.status_code = status
    response.headers = headers or {}
    response.url = FEED_URL
    response.iter_content.return_value = [content] if content else []
    return response


class DetikScraperTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "DETIK_FEED_ENABLED": True,
                "DETIK_PERMISSION_VERIFIED": True,
            }
        )
        self.context = self.app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        self.resolve_host = patch("app.services.http._resolve_public_host")
        self.resolve_host.start()
        self.addCleanup(self.resolve_host.stop)

    @patch("app.services.http.requests.get")
    def test_extracts_only_bounded_metadata_from_official_rss(self, get):
        get.return_value = make_response(headers={"ETag": '"feed-v1"'})

        articles = get_detik_articles()

        self.assertEqual(len(articles), 1)
        self.assertIsInstance(articles[0], Articles)
        self.assertEqual(articles[0].title, "Judul Berita Uji")
        self.assertEqual(articles[0].source.name, "detikcom")
        self.assertEqual(articles[0].author, "Reporter")
        self.assertEqual(articles[0].description, "Ringkasan singkat uji.")
        self.assertLessEqual(len(articles[0].description), 300)
        self.assertEqual(articles[0].urlToImage, "")
        self.assertNotIn("ISI ARTIKEL LENGKAP", articles[0].description)
        self.assertTrue(articles[0].publishedAt.startswith("2026-11-29T08:30:00"))
        self.assertEqual(
            articles[0].url,
            "https://news.detik.com/berita/d-123/contoh-berita",
        )
        self.assertEqual(get.call_args.args[0], FEED_URL)
        self.assertEqual(get.call_args.kwargs["timeout"], (3.05, 10))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertIn(
            "tests@example.test",
            get.call_args.kwargs["headers"]["User-Agent"],
        )

    @patch("app.services.http.requests.get")
    def test_caches_feed_response_for_configured_interval(self, get):
        get.return_value = make_response()

        first_result = get_detik_articles()
        second_result = get_detik_articles()

        self.assertEqual(first_result[0].title, second_result[0].title)
        self.assertEqual(get.call_count, 1)

    @patch("app.services.http.requests.get")
    def test_summary_is_cleaned_and_truncated_to_300_characters(self, get):
        long_summary = b"A" * 350
        get.return_value = make_response(
            content=RSS_FEED.replace(
                b"Ringkasan <strong>singkat</strong> uji.", long_summary
            )
        )

        articles = get_detik_articles()

        self.assertEqual(len(articles[0].description), 300)
        self.assertTrue(articles[0].description.endswith("..."))

    @patch("app.services.http.requests.get")
    def test_sends_conditional_headers_and_reuses_cached_articles_on_304(self, get):
        get.side_effect = [
            make_response(
                headers={
                    "ETag": '"feed-v1"',
                    "Last-Modified": "Sun, 29 Nov 2026 08:30:00 GMT",
                }
            ),
            make_response(304, content=b""),
        ]

        first_result = get_detik_articles()
        keys = _cache_keys(FEED_URL)
        cache.delete(keys["fresh"])
        cache.delete(keys["attempt"])
        second_result = get_detik_articles()

        self.assertEqual(second_result[0].title, first_result[0].title)
        self.assertEqual(get.call_count, 2)
        second_headers = get.call_args_list[1].kwargs["headers"]
        self.assertEqual(second_headers["If-None-Match"], '"feed-v1"')
        self.assertEqual(
            second_headers["If-Modified-Since"],
            "Sun, 29 Nov 2026 08:30:00 GMT",
        )

    @patch("app.services.http.requests.get")
    def test_reports_network_failure_and_observes_minimum_fetch_interval(
        self, get
    ):
        request_starts = []

        def timeout_for_request(*args, **kwargs):
            request_starts.append(
                (args[0], time.monotonic(), kwargs["allow_redirects"])
            )
            raise requests.Timeout("test timeout")

        get.side_effect = timeout_for_request

        with self.assertRaisesRegex(DetikScraperError, "tidak dapat diakses"):
            get_detik_articles()
        self.assertEqual(get.call_count, 3)
        self.assertEqual(request_starts[0][0], FEED_URL)
        self.assertFalse(request_starts[0][2])
        self.assertGreaterEqual(request_starts[1][1] - request_starts[0][1], 1)
        self.assertGreaterEqual(request_starts[2][1] - request_starts[1][1], 1)

        with self.assertRaisesRegex(DetikScraperError, "interval minimal 15 menit"):
            get_detik_articles()
        self.assertEqual(get.call_count, 3)

    @patch("app.services.http.requests.get")
    def test_rejects_redirect_outside_detik(self, get):
        get.return_value = make_response(
            302, headers={"Location": "https://example.org/"}
        )

        with self.assertRaisesRegex(DetikScraperError, "tidak dapat diakses"):
            get_detik_articles()

        self.assertEqual(get.call_count, 1)

    @patch("app.services.http.requests.get")
    def test_disabled_feed_does_not_make_an_upstream_request(self, get):
        disabled_app = create_app(
            {"TESTING": True, "DETIK_FEED_ENABLED": False}
        )

        with disabled_app.app_context(), self.assertRaisesRegex(
            DetikScraperError, "dinonaktifkan"
        ):
            get_detik_articles()

        get.assert_not_called()

    @patch("app.views.get_detik_articles")
    def test_detik_page_renders_indonesian_headlines(self, get_articles):
        get_articles.return_value = [
            Articles(
                source=Sources("detikcom", "", "https://news.detik.com/"),
                author="Redaksi",
                title="Berita uji Detik",
                description="Ringkasan berita.",
                url="https://news.detik.com/berita/d-123/contoh-berita",
                urlToImage="",
                publishedAt="2026-11-29T08:30:00+07:00",
            )
        ]

        response = self.app.test_client().get("/detik")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<html lang="id">', response.data)
        self.assertIn("Berita uji Detik".encode(), response.data)
        self.assertIn(b"news.detik.com", response.data)
        self.assertIn(b"Ringkasan berita.", response.data)


if __name__ == "__main__":
    unittest.main()
