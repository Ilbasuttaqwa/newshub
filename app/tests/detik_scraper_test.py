import unittest
from unittest.mock import Mock, patch

from app import create_app
from app.detik_scraper import DetikScraperError, get_detik_articles
from app.models import Articles, Sources


HOMEPAGE_HTML = b"""
<html><body>
  <article class="list-content__item">
    <h2><a class="media__link"
           href="https://news.detik.com/berita/d-123/contoh-berita">Judul Berita Uji</a></h2>
    <time datetime="2026-11-29T08:30:00+07:00"></time>
  </article>
  <article>
    <h2><a href="https://example.org/bukan-detik">Tautan luar</a></h2>
  </article>
  <article>
    <h2><a href="http://news.detik.com/tidak-aman">Bukan HTTPS</a></h2>
  </article>
</body></html>
"""


class DetikScraperTest(unittest.TestCase):
    def setUp(self):
        from app import detik_scraper

        with detik_scraper._cache_lock:
            detik_scraper._cached_articles = None
            detik_scraper._cached_at = 0

    @patch("app.detik_scraper._requests.get")
    def test_extracts_headline_metadata_without_fetching_article_content(self, get):
        response = Mock()
        response.status_code = 200
        response.content = HOMEPAGE_HTML
        response.url = "https://www.detik.com/"
        get.return_value = response

        articles = get_detik_articles()

        self.assertEqual(len(articles), 1)
        self.assertIsInstance(articles[0], Articles)
        self.assertEqual(articles[0].title, "Judul Berita Uji")
        self.assertEqual(articles[0].source.name, "detikcom")
        self.assertEqual(articles[0].publishedAt, "2026-11-29T08:30:00+07:00")
        self.assertEqual(
            articles[0].url,
            "https://news.detik.com/berita/d-123/contoh-berita",
        )
        self.assertEqual(articles[0].description, "")
        self.assertEqual(get.call_args.args[0], "https://www.detik.com/")
        self.assertEqual(get.call_args.kwargs["timeout"], (3.05, 12))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])

    @patch("app.detik_scraper._requests.get")
    def test_caches_homepage_response(self, get):
        response = Mock()
        response.status_code = 200
        response.content = HOMEPAGE_HTML
        response.url = "https://www.detik.com/"
        get.return_value = response

        first_result = get_detik_articles()
        second_result = get_detik_articles()

        self.assertEqual(first_result[0].title, second_result[0].title)
        self.assertEqual(get.call_count, 1)

    @patch("app.detik_scraper._requests.get")
    def test_reports_network_failure(self, get):
        import requests

        get.side_effect = requests.Timeout("test timeout")

        with self.assertRaisesRegex(DetikScraperError, "tidak dapat diakses"):
            get_detik_articles()

    @patch("app.detik_scraper._requests.get")
    def test_rejects_redirects_outside_detik(self, get):
        response = Mock()
        response.status_code = 200
        response.url = "https://example.org/"
        response.content = HOMEPAGE_HTML
        get.return_value = response

        with self.assertRaisesRegex(DetikScraperError, "domain yang tidak dikenal"):
            get_detik_articles()

    @patch("app.views.get_detik_articles")
    def test_detik_page_renders_indonesian_headlines(self, get_articles):
        app = create_app({"TESTING": True})
        get_articles.return_value = [
            Articles(
                source=Sources("detikcom", "", "https://www.detik.com/"),
                author="Redaksi",
                title="Berita uji Detik",
                description="",
                url="https://news.detik.com/berita/d-123/contoh-berita",
                urlToImage="",
                publishedAt="2026-11-29T08:30:00+07:00",
            )
        ]

        response = app.test_client().get("/detik")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<html lang="id">', response.data)
        self.assertIn("Berita uji Detik".encode(), response.data)
        self.assertIn(b"news.detik.com", response.data)


if __name__ == "__main__":
    unittest.main()
