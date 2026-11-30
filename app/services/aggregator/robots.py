import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from flask import current_app

from ...extensions import cache
from ..http import SafeHTTPError, safe_get

ROBOTS_CACHE_TTL_SECONDS = 24 * 60 * 60


@dataclass(frozen=True)
class RobotsPolicy:
    allowed: bool
    crawl_delay: float | None
    checked_at: datetime
    status: str


def check_robots(feed_url: str) -> RobotsPolicy:
    parsed = urlsplit(feed_url)
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not hostname:
        raise SafeHTTPError("URL feed harus menggunakan HTTPS.")

    user_agent = current_app.config["AGGREGATOR_USER_AGENT"]
    cache_material = f"{parsed.scheme}://{parsed.netloc}|{user_agent}"
    cache_key = (
        "aggregator:robots:"
        + hashlib.sha256(cache_material.encode("utf-8")).hexdigest()
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return RobotsPolicy(**cached)

    robots_url = urlunsplit((parsed.scheme, parsed.netloc, "/robots.txt", "", ""))
    response = safe_get(
        robots_url,
        allowed_hosts={hostname},
        headers={"Accept": "text/plain"},
        aggregator=True,
        timeout=(1, 3),
        max_retries=1,
        max_retry_after_seconds=2,
    )
    checked_at = datetime.now(timezone.utc)
    if response.status_code == 404:
        policy = RobotsPolicy(True, None, checked_at, "not_found_allow")
    elif response.status_code != 200:
        policy = RobotsPolicy(False, None, checked_at, "unavailable")
    else:
        parser = RobotFileParser()
        parser.set_url(robots_url)
        parser.parse(response.text.splitlines())
        delay = parser.crawl_delay(user_agent)
        if delay is None:
            delay = parser.crawl_delay("*")
        policy = RobotsPolicy(
            parser.can_fetch(user_agent, feed_url),
            float(delay) if delay is not None else None,
            checked_at,
            "checked",
        )

    cache.set(cache_key, policy.__dict__, timeout=ROBOTS_CACHE_TTL_SECONDS)
    return policy
