import os
from collections.abc import Mapping


def _environment_flag(name: str, *, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    APP_ENV = "development"
    CACHE_TYPE = "SimpleCache"

    @classmethod
    def from_environment(cls) -> dict[str, object]:
        return {
            "APP_ENV": cls.APP_ENV,
            "DEBUG": False,
            "TESTING": False,
            "SECRET_KEY": os.getenv("SECRET_KEY", "").strip() or None,
            "NEWS_API_KEY": os.getenv("NEWS_API_KEY", "").strip(),
            "NEWS_API_PRODUCTION_ALLOWED": _environment_flag(
                "NEWS_API_PRODUCTION_ALLOWED"
            ),
            "REDIS_URL": os.getenv("REDIS_URL", "").strip(),
            "AGGREGATOR_USER_AGENT": os.getenv(
                "AGGREGATOR_USER_AGENT", ""
            ).strip(),
            "AGGREGATOR_CONTACT_EMAIL": os.getenv(
                "AGGREGATOR_CONTACT_EMAIL", ""
            ).strip(),
            "DETIK_RSS_URL": os.getenv(
                "DETIK_RSS_URL", "https://news.detik.com/rss"
            ).strip(),
            "DETIK_FEED_ENABLED": _environment_flag("DETIK_FEED_ENABLED"),
            "DETIK_PERMISSION_VERIFIED": _environment_flag(
                "DETIK_PERMISSION_VERIFIED"
            ),
            "CACHE_TYPE": cls.CACHE_TYPE,
            "CACHE_DEFAULT_TIMEOUT": 120,
            "CACHE_THRESHOLD": 128,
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
        return config


class TestConfig(Config):
    APP_ENV = "testing"

    @classmethod
    def from_environment(cls) -> dict[str, object]:
        config = super().from_environment()
        config.update(
            {
                "TESTING": True,
                "DETIK_FEED_ENABLED": False,
                "DETIK_PERMISSION_VERIFIED": False,
                "AGGREGATOR_USER_AGENT": (
                    "NewsHubBot/1.0 (+https://example.test/bot; "
                    "tests@example.test)"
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

    required = ("SECRET_KEY", "REDIS_URL")
    missing = [
        name
        for name in required
        if not isinstance(config.get(name), str) or not config[name].strip()
    ]
    if config.get("DETIK_FEED_ENABLED"):
        if not config.get("DETIK_PERMISSION_VERIFIED"):
            missing.append("DETIK_PERMISSION_VERIFIED")
        user_agent = config.get("AGGREGATOR_USER_AGENT")
        contact = config.get("AGGREGATOR_CONTACT_EMAIL")
        if not isinstance(user_agent, str) or not user_agent.strip():
            missing.append("AGGREGATOR_USER_AGENT")
        if not isinstance(contact, str) or not contact.strip():
            missing.append("AGGREGATOR_CONTACT_EMAIL")
        elif not isinstance(user_agent, str) or contact not in user_agent:
            missing.append("AGGREGATOR_USER_AGENT (harus mencantumkan kontak)")
    if config.get("NEWS_API_PRODUCTION_ALLOWED") and not str(
        config.get("NEWS_API_KEY", "")
    ).strip():
        missing.append("NEWS_API_KEY")

    if missing:
        names = ", ".join(missing)
        raise RuntimeError(f"Konfigurasi production belum lengkap: {names}.")
