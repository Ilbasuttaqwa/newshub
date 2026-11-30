import os
import unittest
from unittest.mock import patch

from app import create_app


class AppConfigTest(unittest.TestCase):
    def test_development_config_reads_debug_flag(self):
        with patch.dict(os.environ, {"FLASK_DEBUG": "true"}, clear=True):
            app = create_app(config_name="development")

        self.assertTrue(app.config["DEBUG"])
        self.assertEqual(app.config["CACHE_TYPE"], "SimpleCache")

    def test_test_config_keeps_existing_test_factory_call_shape(self):
        app = create_app({"TESTING": True})

        self.assertEqual(app.config["APP_ENV"], "testing")
        self.assertEqual(app.test_client().get("/health").json["status"], "ok")
        self.assertFalse(app.config["DETIK_FEED_ENABLED"])

    def test_production_requires_runtime_secrets_and_redis(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(
                RuntimeError, "SECRET_KEY, REDIS_URL"
            ):
                create_app(config_name="production")

    def test_production_rejects_enabled_newsapi_without_key(self):
        with patch.dict(
            os.environ, {"NEWS_API_PRODUCTION_ALLOWED": "true"}, clear=True
        ):
            with self.assertRaisesRegex(RuntimeError, "NEWS_API_KEY"):
                create_app(
                    config_name="production",
                    test_config={
                        "SECRET_KEY": "test-secret",
                        "REDIS_URL": "redis://localhost:6379/0",
                        "CACHE_REDIS_URL": "redis://localhost:6379/0",
                    },
                )

    def test_production_uses_redis_and_secure_cookies(self):
        app = create_app(
            config_name="production",
            test_config={
                "SECRET_KEY": "test-secret",
                "REDIS_URL": "redis://localhost:6379/0",
                "CACHE_REDIS_URL": "redis://localhost:6379/0",
                "NEWS_API_KEY": "test-key",
            },
        )

        self.assertEqual(app.config["CACHE_TYPE"], "RedisCache")
        self.assertFalse(app.config["DEBUG"])
        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])

    def test_production_cannot_enable_unverified_detik_feed(self):
        with self.assertRaisesRegex(RuntimeError, "DETIK_PERMISSION_VERIFIED"):
            create_app(
                config_name="production",
                test_config={
                    "SECRET_KEY": "test-secret",
                    "REDIS_URL": "redis://localhost:6379/0",
                    "CACHE_REDIS_URL": "redis://localhost:6379/0",
                    "NEWS_API_KEY": "test-key",
                    "DETIK_FEED_ENABLED": True,
                },
            )

    def test_production_requires_contact_inside_aggregator_user_agent(self):
        with self.assertRaisesRegex(RuntimeError, "mencantumkan kontak"):
            create_app(
                config_name="production",
                test_config={
                    "SECRET_KEY": "test-secret",
                    "REDIS_URL": "redis://localhost:6379/0",
                    "CACHE_REDIS_URL": "redis://localhost:6379/0",
                    "NEWS_API_KEY": "test-key",
                    "DETIK_FEED_ENABLED": True,
                    "DETIK_PERMISSION_VERIFIED": True,
                    "AGGREGATOR_USER_AGENT": "NewsHubBot/1.0",
                    "AGGREGATOR_CONTACT_EMAIL": "ops@example.test",
                },
            )


if __name__ == "__main__":
    unittest.main()
