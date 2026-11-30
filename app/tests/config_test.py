import os
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from app import create_app


def valid_production_config(**overrides):
    config = {
        "SECRET_KEY": "test-secret",
        "REDIS_URL": "redis://localhost:6379/0",
        "CACHE_REDIS_URL": "redis://localhost:6379/0",
        "RATELIMIT_STORAGE_URI": "redis://localhost:6379/0",
        "RATELIMIT_ENABLED": False,
        "DATABASE_URL": "postgresql+psycopg2://test:test@localhost/newshub",
        "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg2://test:test@localhost/newshub",
        "CRON_SECRET": "test-cron-secret",
        "SITE_URL": "https://newshub.example.test",
        "CONTACT_EMAIL": "ops@example.test",
        "AGGREGATOR_USER_AGENT": (
            "NewsHubBot/1.0 (+https://example.test; ops@example.test)"
        ),
        "AGGREGATOR_CONTACT_EMAIL": "ops@example.test",
        "ADMIN_USERNAME": "test-admin",
        "ADMIN_PASSWORD_HASH": generate_password_hash("test-only-password"),
        "NEWS_API_KEY": "test-key",
    }
    config.update(overrides)
    return config


class AppConfigTest(unittest.TestCase):
    def test_development_config_reads_debug_flag(self):
        with patch.dict(os.environ, {"FLASK_DEBUG": "true"}, clear=True):
            app = create_app(config_name="development")

        self.assertTrue(app.config["DEBUG"])
        self.assertEqual(app.config["CACHE_TYPE"], "SimpleCache")

    def test_postgres_urls_use_the_installed_psycopg2_driver(self):
        with patch.dict(
            os.environ,
            {"DATABASE_URL": "postgres://test:test@localhost/newshub"},
            clear=True,
        ):
            app = create_app(config_name="development")

        self.assertEqual(
            app.config["SQLALCHEMY_DATABASE_URI"],
            "postgresql+psycopg2://test:test@localhost/newshub",
        )

    def test_test_config_keeps_existing_test_factory_call_shape(self):
        app = create_app({"TESTING": True})

        self.assertEqual(app.config["APP_ENV"], "testing")
        self.assertEqual(app.test_client().get("/health").json["status"], "ok")
        self.assertFalse(app.config["DETIK_FEED_ENABLED"])

    def test_production_requires_runtime_secrets_and_redis(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "SECRET_KEY, REDIS_URL"):
                create_app(config_name="production")

    def test_production_rejects_enabled_newsapi_without_key(self):
        with patch.dict(
            os.environ, {"NEWS_API_PRODUCTION_ALLOWED": "true"}, clear=True
        ):
            with self.assertRaisesRegex(RuntimeError, "NEWS_API_KEY"):
                create_app(
                    config_name="production",
                    test_config=valid_production_config(NEWS_API_KEY=""),
                )

    def test_production_uses_redis_and_secure_cookies(self):
        app = create_app(
            config_name="production",
            test_config=valid_production_config(),
        )

        self.assertEqual(app.config["CACHE_TYPE"], "RedisCache")
        self.assertFalse(app.config["DEBUG"])
        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])

    def test_production_requires_https_site_url(self):
        with self.assertRaisesRegex(RuntimeError, "SITE_URL \\(harus HTTPS\\)"):
            create_app(
                config_name="production",
                test_config=valid_production_config(
                    SITE_URL="http://newshub.example.test"
                ),
            )

    def test_production_requires_redis_for_rate_limiting(self):
        with self.assertRaisesRegex(
            RuntimeError, "RATELIMIT_STORAGE_URI \\(production harus Redis\\)"
        ):
            create_app(
                config_name="production",
                test_config=valid_production_config(RATELIMIT_STORAGE_URI="memory://"),
            )

    def test_production_requires_a_sufficient_cron_secret(self):
        with self.assertRaisesRegex(RuntimeError, "CRON_SECRET \\(minimal 16"):
            create_app(
                config_name="production",
                test_config=valid_production_config(CRON_SECRET="short"),
            )

    def test_production_cannot_enable_unverified_detik_feed(self):
        with self.assertRaisesRegex(RuntimeError, "DETIK_PERMISSION_VERIFIED"):
            create_app(
                config_name="production",
                test_config=valid_production_config(
                    DETIK_FEED_ENABLED=True,
                ),
            )

    def test_production_requires_contact_inside_aggregator_user_agent(self):
        with self.assertRaisesRegex(RuntimeError, "mencantumkan kontak"):
            create_app(
                config_name="production",
                test_config=valid_production_config(
                    DETIK_FEED_ENABLED=True,
                    DETIK_PERMISSION_VERIFIED=True,
                    AGGREGATOR_USER_AGENT="NewsHubBot/1.0",
                    AGGREGATOR_CONTACT_EMAIL="ops@example.test",
                ),
            )


if __name__ == "__main__":
    unittest.main()
