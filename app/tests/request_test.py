import json
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

from werkzeug.security import generate_password_hash

from app import create_app
from app.models import Articles
from app.request import NewsAPIError, businessArticles, get_news_source, techArticles


def make_response(payload):
    response = Mock()
    response.status_code = 200
    response.headers = {}
    response.url = "https://newsapi.org/v2/test"
    response.iter_content.return_value = [json.dumps(payload).encode("utf-8")]
    response.json.return_value = payload
    return response


class NewsRequestTest(unittest.TestCase):
    def setUp(self):
        self.api_key = f"test-key-{self._testMethodName}"
        self.app = create_app({"TESTING": True, "NEWS_API_KEY": self.api_key})
        self.client = self.app.test_client()
        self.resolve_host = patch("app.services.http._resolve_public_host")
        self.resolve_host.start()
        self.addCleanup(self.resolve_host.stop)

    @patch("app.request.requests.get")
    def test_category_articles_are_normalized_and_use_timeout(self, get):
        sources_response = make_response(
            {
                "status": "ok",
                "sources": [{"id": "test-source", "name": "Test News"}],
            }
        )
        articles_response = make_response(
            {
                "status": "ok",
                "articles": [
                    {
                        "source": {"id": "test-source", "name": "Test News"},
                        "title": "A test story",
                        "url": "https://example.com/story",
                        "publishedAt": "2025-01-02T03:04:05Z",
                    }
                ],
            }
        )
        get.side_effect = [sources_response, articles_response]

        with self.app.app_context():
            articles = businessArticles()
            cached_articles = businessArticles()

        self.assertEqual(len(articles), 1)
        self.assertIsInstance(articles[0], Articles)
        self.assertEqual(articles[0].source.name, "Test News")
        self.assertEqual(articles[0].title, "A test story")
        self.assertEqual(cached_articles[0].title, "A test story")
        self.assertEqual(get.call_count, 2)
        sources_call, headlines_call = get.call_args_list
        self.assertEqual(sources_call.kwargs["params"]["category"], "business")
        self.assertEqual(sources_call.kwargs["params"]["country"], "id")
        self.assertEqual(sources_call.kwargs["headers"]["X-Api-Key"], self.api_key)
        self.assertEqual(headlines_call.kwargs["params"]["sources"], "test-source")
        self.assertNotIn("country", headlines_call.kwargs["params"])
        self.assertGreater(headlines_call.kwargs["timeout"][1], 0)

    @patch("app.request.requests.get")
    def test_publisher_directory_uses_supported_country_filter(self, get):
        response = make_response(
            {
                "status": "ok",
                "sources": [
                    {
                        "id": "penerbit-uji",
                        "name": "Penerbit Uji",
                        "description": "Sumber berita untuk pengujian.",
                        "url": "https://example.com/",
                    }
                ],
            }
        )
        get.return_value = response

        with self.app.app_context():
            sources = get_news_source()

        self.assertEqual(sources[0].name, "Penerbit Uji")
        self.assertEqual(get.call_args.kwargs["params"]["country"], "id")
        self.assertEqual(get.call_args.kwargs["headers"]["X-Api-Key"], self.api_key)
        self.assertNotIn("language", get.call_args.kwargs["params"])

    @patch("app.request.requests.get")
    def test_upstream_error_is_reported(self, get):
        response = make_response(
            {
                "status": "error",
                "message": "API key is invalid",
            }
        )
        get.return_value = response

        with (
            self.app.app_context(),
            self.assertRaisesRegex(NewsAPIError, "menolak permintaan"),
        ):
            techArticles()

    def test_missing_api_key_returns_helpful_service_error(self):
        client = create_app({"TESTING": True, "NEWS_API_KEY": ""}).test_client()
        paths = (
            "/",
            "/headlines",
            "/articles",
            "/sources",
            "/category/business",
            "/category/tech",
            "/category/entertainment",
            "/category/science",
            "/category/sports",
            "/category/health",
        )

        for path in paths:
            with self.subTest(path=path):
                response = client.get(path)
                expected_status = 200 if path == "/sources" else 503
                self.assertEqual(response.status_code, expected_status)
                if path == "/sources":
                    self.assertIn(b"sementara tidak tersedia", response.data)
                    self.assertIn(b"Kompas.com", response.data)
                    self.assertIn(b"Tribun Jatim", response.data)
                else:
                    self.assertIn(b"gangguan", response.data)

    @patch("app.request.requests.get")
    def test_newsapi_is_disabled_in_production_until_plan_is_approved(self, get):
        app = create_app(
            config_name="production",
            test_config={
                "SECRET_KEY": "test-secret",
                "REDIS_URL": "redis://localhost:6379/0",
                "CACHE_REDIS_URL": "redis://localhost:6379/0",
                "RATELIMIT_STORAGE_URI": "redis://localhost:6379/0",
                "RATELIMIT_ENABLED": False,
                "DATABASE_URL": "postgresql+psycopg2://test:test@localhost/newshub",
                "SQLALCHEMY_DATABASE_URI": (
                    "postgresql+psycopg2://test:test@localhost/newshub"
                ),
                "CRON_SECRET": "test-cron-secret",
                "SITE_URL": "https://newshub.example.test",
                "CONTACT_EMAIL": "ops@example.test",
                "AGGREGATOR_USER_AGENT": (
                    "NewsHubBot/1.0 (+https://example.test; ops@example.test)"
                ),
                "AGGREGATOR_CONTACT_EMAIL": "ops@example.test",
                "ADMIN_USERNAME": "test-admin",
                "ADMIN_PASSWORD_HASH": generate_password_hash("test-only-password"),
                "NEWS_API_KEY": self.api_key,
                "NEWS_API_PRODUCTION_ALLOWED": False,
            },
        )

        with (
            app.app_context(),
            self.assertRaisesRegex(NewsAPIError, "dinonaktifkan di production"),
        ):
            businessArticles()

        get.assert_not_called()

    @patch("app.request.requests.get")
    def test_homepage_renders_normalized_article(self, get):
        sources_response = make_response(
            {
                "status": "ok",
                "sources": [{"id": "homepage-source", "name": "Test News"}],
            }
        )
        articles_response = make_response(
            {
                "status": "ok",
                "articles": [
                    {
                        "source": {"name": "Test News"},
                        "title": "A story from the homepage",
                        "description": "A short summary.",
                        "url": "https://example.com/home-story",
                        "urlToImage": "",
                        "publishedAt": "2025-01-02T03:04:05Z",
                    }
                ],
            }
        )
        get.side_effect = [sources_response, articles_response]

        page = self.client.get("/")

        self.assertEqual(page.status_code, 200)
        self.assertIn(b"A story from the homepage", page.data)
        self.assertIn(b"Test News", page.data)

    def test_health_check_does_not_depend_on_newsapi(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok", "database": "ok"})

    def test_upstream_error_details_are_not_rendered(self):
        with patch(
            "app.views.publishedArticles",
            side_effect=NewsAPIError("token-secret"),
        ):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 503)
        self.assertIn(b"gangguan", response.data)
        self.assertNotIn(b"token-secret", response.data)

    def test_every_content_route_renders_in_indonesian(self):
        routes = (
            ("/detik", "get_detik_articles"),
            ("/", "publishedArticles"),
            ("/headlines", "topHeadlines"),
            ("/articles", "randomArticles"),
            ("/sources", "get_news_source"),
            ("/category/business", "businessArticles"),
            ("/category/tech", "techArticles"),
            ("/category/entertainment", "entArticles"),
            ("/category/science", "scienceArticles"),
            ("/category/sports", "sportArticles"),
            ("/category/health", "healthArticles"),
        )

        with ExitStack() as stack:
            for _, fetcher_name in routes:
                stack.enter_context(patch(f"app.views.{fetcher_name}", return_value=[]))

            for path, _ in routes:
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(b'<html lang="id">', response.data)
                    if path == "/sources":
                        self.assertIn(b"Kompas.com", response.data)
                        self.assertIn(b"Tribun Jatim", response.data)
                    if path == "/detik":
                        self.assertIn(b"noindex,follow", response.data)

    def test_static_stylesheet_and_favicon_are_available(self):
        stylesheet = self.client.get("/static/assets/css/style.css")
        screenshot = self.client.get("/static/assets/img/screenshot.PNG")
        favicon = self.client.get("/favicon.ico")

        try:
            self.assertEqual(stylesheet.status_code, 200)
            self.assertEqual(screenshot.status_code, 200)
            self.assertEqual(favicon.status_code, 200)
        finally:
            stylesheet.close()
            screenshot.close()
            favicon.close()


if __name__ == "__main__":
    unittest.main()
