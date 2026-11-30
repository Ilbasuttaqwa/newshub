from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ...extensions import db
from ...models import ExternalItem, Source, SourceFetchLog, TakedownRequest
from ..http import SafeHTTPError, safe_get
from .parser import FeedParseError, parse_feed
from .robots import ROBOTS_CACHE_TTL_SECONDS, check_robots

MAX_FETCHES_PER_CRON = 1
FAILURE_DISABLE_THRESHOLD = 5


@dataclass(frozen=True)
class FetchResult:
    source_id: int
    status: str
    message: str
    item_count: int = 0


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _is_due(source: Source, now: datetime) -> bool:
    if source.last_fetched_at is None:
        return True
    interval = max(source.fetch_interval_minutes * 60, source.robots_crawl_delay or 0)
    return now - _as_utc(source.last_fetched_at) >= timedelta(seconds=interval)


def _finish(
    source: Source,
    log: SourceFetchLog,
    status: str,
    message: str,
    *,
    item_count: int = 0,
    update_fetch_time: bool = True,
) -> FetchResult:
    completed_at = datetime.now(timezone.utc)
    log.status = status
    log.message = message[:500]
    log.item_count = item_count
    log.completed_at = completed_at
    source.last_status = f"{status}: {message}"[:500]
    if update_fetch_time:
        source.last_fetched_at = completed_at
    db.session.commit()
    return FetchResult(source.id, status, message[:500], item_count)


def _record_failure(source: Source, log: SourceFetchLog, message: str) -> FetchResult:
    source.fail_count += 1
    if source.fail_count >= FAILURE_DISABLE_THRESHOLD:
        source.enabled = False
        message = "Sumber dinonaktifkan setelah kegagalan berulang."
    return _finish(source, log, "error", message)


def _fetch_headers(source: Source) -> dict[str, str]:
    headers = {"Accept": "application/rss+xml, application/atom+xml, application/xml"}
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified
    return headers


def _save_items(source_id: int, entries) -> int:
    hashes = [entry.url_hash for entry in entries]
    if not hashes:
        return 0
    existing = set(
        db.session.execute(
            select(ExternalItem.url_hash).where(ExternalItem.url_hash.in_(hashes))
        ).scalars()
    )
    new_items = [
        ExternalItem(
            source_id=source_id,
            title=entry.title,
            summary=entry.summary,
            url=entry.url,
            url_hash=entry.url_hash,
            author=entry.author,
            category=entry.category,
            published_at=entry.published_at,
        )
        for entry in entries
        if entry.url_hash not in existing
    ]
    inserted = 0
    for item in new_items:
        try:
            with db.session.begin_nested():
                db.session.add(item)
                db.session.flush()
            inserted += 1
        except IntegrityError:
            continue
    return inserted


def fetch_source(
    source_id: int,
    *,
    force: bool = False,
    dry_run: bool = False,
) -> FetchResult:
    source = db.session.get(Source, source_id)
    if source is None:
        return FetchResult(source_id, "not_found", "Sumber tidak ditemukan.")

    log = SourceFetchLog(source_id=source_id, status="running")
    db.session.add(log)
    now = datetime.now(timezone.utc)
    if not source.permission_verified:
        source.enabled = False
        return _finish(source, log, "skipped", "Izin sumber belum diverifikasi.")
    if not source.enabled and not dry_run:
        return _finish(
            source,
            log,
            "skipped",
            "Sumber belum diaktifkan.",
            update_fetch_time=False,
        )
    if not force and not dry_run and not _is_due(source, now):
        return _finish(
            source,
            log,
            "not_due",
            "Interval pengambilan sumber belum tercapai.",
            update_fetch_time=False,
        )
    if source.method != "rss":
        return _record_failure(source, log, "Metode sumber belum didukung.")

    try:
        if _robots_check_due(source, now):
            policy = check_robots(source.feed_url)
            source.robots_checked_at = policy.checked_at
            source.robots_allowed = policy.allowed
            source.robots_crawl_delay = policy.crawl_delay
            if not policy.allowed:
                source.enabled = False
                source.fail_count += 1
                return _finish(
                    source,
                    log,
                    "robots_blocked",
                    "robots.txt melarang pengambilan feed; sumber dinonaktifkan.",
                )
        if not source.robots_allowed:
            source.enabled = False
            return _finish(
                source,
                log,
                "robots_blocked",
                "robots.txt belum diverifikasi atau tidak mengizinkan feed.",
            )

        hostname = (urlsplit(source.feed_url).hostname or "").lower()
        response = safe_get(
            source.feed_url,
            allowed_hosts={hostname},
            params=None,
            headers=_fetch_headers(source),
            aggregator=True,
            timeout=(1, 3),
            max_retries=1,
            max_retry_after_seconds=2,
        )
        if response.status_code == 304:
            source.fail_count = 0
            return _finish(source, log, "not_modified", "Feed belum berubah.")
        response.raise_for_status()
        entries = parse_feed(response.content)
        item_count = 0 if dry_run else _save_items(source.id, entries)
        source.etag = response.headers.get("ETag", source.etag)
        source.last_modified = response.headers.get(
            "Last-Modified", source.last_modified
        )
        source.fail_count = 0
        return _finish(
            source,
            log,
            "tested" if dry_run else "success",
            "Feed berhasil diuji." if dry_run else "Feed berhasil diperbarui.",
            item_count=item_count,
        )
    except (FeedParseError, SafeHTTPError, requests.RequestException) as error:
        db.session.rollback()
        source = db.session.get(Source, source_id)
        log = SourceFetchLog(source_id=source_id, status="error")
        db.session.add(log)
        return _record_failure(source, log, str(error) or "Pengambilan feed gagal.")


def _robots_check_due(source: Source, now: datetime) -> bool:
    checked_at = source.robots_checked_at
    if checked_at is None:
        return True
    return now - _as_utc(checked_at) >= timedelta(seconds=ROBOTS_CACHE_TTL_SECONDS)


def fetch_due_sources() -> list[FetchResult]:
    sources = (
        db.session.execute(
            select(Source)
            .where(Source.enabled.is_(True), Source.permission_verified.is_(True))
            .order_by(Source.last_fetched_at.asc().nulls_first(), Source.id.asc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    now = datetime.now(timezone.utc)
    due_sources = [source for source in sources if _is_due(source, now)][
        :MAX_FETCHES_PER_CRON
    ]
    return [fetch_source(source.id) for source in due_sources]


def cleanup_old_items(retention_days: int) -> dict[str, int]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    deleted_items = (
        db.session.execute(
            delete(ExternalItem).where(ExternalItem.fetched_at < cutoff)
        ).rowcount
        or 0
    )
    deleted_requests = (
        db.session.execute(
            delete(TakedownRequest).where(TakedownRequest.created_at < cutoff)
        ).rowcount
        or 0
    )
    db.session.commit()
    return {"items": deleted_items, "takedown_requests": deleted_requests}


def fetch_results_as_dict(results: list[FetchResult]) -> list[dict[str, object]]:
    return [asdict(result) for result in results]
