import os
import secrets
from collections.abc import Mapping


def _environment_flag(name: str, *, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _database_uri() -> str:
    value = os.getenv("DATABASE_URL", "").strip()
    if value.startswith("postgres://"):
        value = f"postgresql://{value[len('postgres://') :]}"
    if value.startswith("postgresql://"):
        value = f"postgresql+psycopg2://{value[len('postgresql://') :]}"
    return value


class Config:
    APP_ENV = "development"
    CACHE_TYPE = "SimpleCache"

    @classmethod
    def from_environment(cls) -> dict[str, object]:
        database_url = _database_uri()
        if cls.APP_ENV == "testing":
            database_url = os.getenv("TEST_DATABASE_URL", "sqlite://")
        elif cls.APP_ENV != "production" and not database_url:
            database_url = "sqlite:///newshub.sqlite3"
        return {
            "APP_ENV": cls.APP_ENV,
            "DEBUG": False,
            "TESTING": False,
            "SECRET_KEY": os.getenv("SECRET_KEY", "").strip() or None,
            "DATABASE_URL": _database_uri(),
            "SQLALCHEMY_DATABASE_URI": database_url,
            "SQLALCHEMY_TRACK_MODIFICATIONS": False,
            "SQLALCHEMY_ENGINE_OPTIONS": {},
            "CRON_SECRET": os.getenv("CRON_SECRET", "").strip(),
            "SITE_URL": os.getenv("SITE_URL", "").strip().rstrip("/"),
            "CONTACT_EMAIL": os.getenv("CONTACT_EMAIL", "").strip(),
            "ADMIN_USERNAME": os.getenv("ADMIN_USERNAME", "").strip(),
            "ADMIN_PASSWORD_HASH": os.getenv("ADMIN_PASSWORD_HASH", "").strip(),
            "TAKEDOWN_RETENTION_DAYS": 90,
            "NEWS_API_KEY": os.getenv("NEWS_API_KEY", "").strip(),
            "NEWS_API_PRODUCTION_ALLOWED": _environment_flag(
                "NEWS_API_PRODUCTION_ALLOWED"
            ),
            "REDIS_URL": os.getenv("REDIS_URL", "").strip(),
            "AGGREGATOR_USER_AGENT": os.getenv("AGGREGATOR_USER_AGENT", "").strip(),
            "AGGREGATOR_CONTACT_EMAIL": os.getenv(
                "AGGREGATOR_CONTACT_EMAIL", ""
            ).strip(),
            "DETIK_RSS_URL": os.getenv(
                "DETIK_RSS_URL", "https://news.detik.com/rss"
            ).strip(),
            "DETIK_FEED_ENABLED": _environment_flag("DETIK_FEED_ENABLED"),
            "DETIK_PERMISSION_VERIFIED": _environment_flag("DETIK_PERMISSION_VERIFIED"),
            "CACHE_TYPE": cls.CACHE_TYPE,
            "CACHE_DEFAULT_TIMEOUT": 120,
            "CACHE_THRESHOLD": 128,
            "RATELIMIT_ENABLED": _environment_flag("RATELIMIT_ENABLED", default=True),
            "RATELIMIT_STORAGE_URI": os.getenv(
                "RATELIMIT_STORAGE_URI", "memory://"
            ).strip(),
            "RATELIMIT_DEFAULT": "300 per minute",
            "PROXY_FIX_ENABLED": False,
            "NEWS_API_CACHE_TTL": 120,
            "DETIK_CACHE_TTL": 900,
            "HTTP_TIMEOUT": (3.05, 10),
            "HTTP_MAX_RESPONSE_BYTES": 2 * 1024 * 1024,
            "HTTP_MAX_REDIRECTS": 3,
            "HTTP_MAX_RETRIES": 2,
            "HTTP_RETRY_BACKOFF": 0.25,
            "HTTP_MAX_RETRY_AFTER_SECONDS": 10,
            "AGGREGATOR_MIN_REQUEST_INTERVAL_SECONDS": 1,
            "SESSION_COOKIE_HTTPONLY": True,
            "SESSION_COOKIE_SAMESITE": "Lax",
            "SESSION_COOKIE_SECURE": False,
        }


class DevelopmentConfig(Config):
    APP_ENV = "development"

    @classmethod
    def from_environment(cls) -> dict[str, object]:
        config = super().from_environment()
        config["DEBUG"] = _environment_flag("FLASK_DEBUG")
        if not config["SECRET_KEY"]:
            config["SECRET_KEY"] = secrets.token_urlsafe(32)
        return config


class TestConfig(Config):
    APP_ENV = "testing"

    @classmethod
    def from_environment(cls) -> dict[str, object]:
        config = super().from_environment()
        config.update(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "RATELIMIT_ENABLED": False,
                "DETIK_FEED_ENABLED": False,
                "DETIK_PERMISSION_VERIFIED": False,
                "AGGREGATOR_USER_AGENT": (
                    "NewsHubBot/1.0 (+https://example.test/bot; tests@example.test)"
                ),
                "AGGREGATOR_CONTACT_EMAIL": "tests@example.test",
                "HTTP_RETRY_BACKOFF": 0,
            }
        )
        return config


class ProductionConfig(Config):
    APP_ENV = "production"
    CACHE_TYPE = "RedisCache"

    @classmethod
    def from_environment(cls) -> dict[str, object]:
        config = super().from_environment()
        config["SESSION_COOKIE_SECURE"] = True
        config["CACHE_REDIS_URL"] = config["REDIS_URL"]
        config["RATELIMIT_STORAGE_URI"] = config["REDIS_URL"]
        config["RATELIMIT_ENABLED"] = True
        config["PROXY_FIX_ENABLED"] = True
        config["SQLALCHEMY_ENGINE_OPTIONS"] = {
            "pool_pre_ping": True,
            "pool_size": 2,
            "max_overflow": 1,
            "pool_recycle": 300,
        }
        return config


CONFIGURATIONS = {
    DevelopmentConfig.APP_ENV: DevelopmentConfig,
    TestConfig.APP_ENV: TestConfig,
    ProductionConfig.APP_ENV: ProductionConfig,
}


def load_config(name: str) -> dict[str, object]:
    try:
        config_class = CONFIGURATIONS[name.lower()]
    except KeyError as error:
        supported = ", ".join(sorted(CONFIGURATIONS))
        raise ValueError(f"APP_ENV harus salah satu dari: {supported}.") from error
    return config_class.from_environment()


def validate_config(config: Mapping[str, object]) -> None:
    if config.get("APP_ENV") != ProductionConfig.APP_ENV:
        return

    required = (
        "SECRET_KEY",
        "REDIS_URL",
        "DATABASE_URL",
        "CRON_SECRET",
        "SITE_URL",
        "CONTACT_EMAIL",
        "ADMIN_USERNAME",
        "ADMIN_PASSWORD_HASH",
        "AGGREGATOR_USER_AGENT",
        "AGGREGATOR_CONTACT_EMAIL",
    )
    missing = [
        name
        for name in required
        if not isinstance(config.get(name), str) or not config[name].strip()
    ]
    user_agent = config.get("AGGREGATOR_USER_AGENT")
    aggregator_contact = config.get("AGGREGATOR_CONTACT_EMAIL")
    if (
        isinstance(aggregator_contact, str)
        and aggregator_contact
        and isinstance(user_agent, str)
        and aggregator_contact not in user_agent
    ):
        missing.append("AGGREGATOR_USER_AGENT (harus mencantumkan kontak)")
    if config.get("DETIK_FEED_ENABLED") and not config.get("DETIK_PERMISSION_VERIFIED"):
        missing.append("DETIK_PERMISSION_VERIFIED")
    cron_secret = str(config.get("CRON_SECRET", ""))
    if cron_secret and len(cron_secret) < 16:
        missing.append("CRON_SECRET (minimal 16 karakter)")
    if (
        config.get("NEWS_API_PRODUCTION_ALLOWED")
        and not str(config.get("NEWS_API_KEY", "")).strip()
    ):
        missing.append("NEWS_API_KEY")
    site_url = str(config.get("SITE_URL", ""))
    if site_url and not site_url.startswith("https://"):
        missing.append("SITE_URL (harus HTTPS)")
    database_uri = str(config.get("SQLALCHEMY_DATABASE_URI", ""))
    if database_uri and not database_uri.startswith("postgresql+psycopg2://"):
        missing.append("DATABASE_URL (production harus PostgreSQL)")
    redis_url = str(config.get("REDIS_URL", ""))
    if redis_url and not redis_url.startswith(("redis://", "rediss://")):
        missing.append("REDIS_URL (harus menggunakan redis:// atau rediss://)")
    rate_limit_storage = str(config.get("RATELIMIT_STORAGE_URI", ""))
    if not rate_limit_storage.startswith(("redis://", "rediss://")):
        missing.append("RATELIMIT_STORAGE_URI (production harus Redis)")

    if missing:
        names = ", ".join(missing)
        raise RuntimeError(f"Konfigurasi production belum lengkap: {names}.")
