import ipaddress
import json
import math
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Collection, Mapping
from urllib.parse import urljoin, urlsplit

import requests
from flask import current_app, has_app_context

from ..extensions import cache


class SafeHTTPError(RuntimeError):
    """Raised when an outbound request violates policy or cannot complete safely."""


@dataclass(frozen=True)
class HTTPResponse:
    status_code: int
    url: str
    headers: Mapping[str, str]
    content: bytes

    @property
    def text(self) -> str:
        content_type = self.headers.get("Content-Type", "")
        charset = "utf-8"
        for parameter in content_type.split(";")[1:]:
            key, separator, value = parameter.strip().partition("=")
            if separator and key.lower() == "charset":
                charset = value.strip('"\' ')
                break
        return self.content.decode(charset, errors="replace")

    def json(self):
        return json.loads(self.content.decode("utf-8-sig"))

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"HTTP {self.status_code} for {self.url}",
                response=self,
            )


def _setting(name: str, default):
    if not has_app_context():
        return default
    return current_app.config.get(name, default)


def _validate_url(url: str, allowed_hosts: Collection[str]):
    try:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").rstrip(".").lower()
        port = parsed.port
    except ValueError as error:
        raise SafeHTTPError("URL upstream tidak valid.") from error

    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise SafeHTTPError("URL upstream harus menggunakan HTTP(S) yang valid.")

    if port is not None and port != (443 if parsed.scheme.lower() == "https" else 80):
        raise SafeHTTPError("Port URL upstream tidak diizinkan.")

    hosts = {host.rstrip(".").lower() for host in allowed_hosts}
    if not any(hostname == host or hostname.endswith(f".{host}") for host in hosts):
        raise SafeHTTPError("Host URL upstream tidak diizinkan.")

    return parsed, hostname


def _resolve_public_host(hostname: str, port: int) -> None:
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None

    if literal is not None:
        addresses = [literal]
    else:
        try:
            addresses = [
                ipaddress.ip_address(result[4][0])
                for result in socket.getaddrinfo(
                    hostname, port, type=socket.SOCK_STREAM
                )
            ]
        except (OSError, ValueError) as error:
            raise SafeHTTPError("Host upstream tidak dapat diverifikasi.") from error

    if not addresses or any(not address.is_global for address in addresses):
        raise SafeHTTPError("Host upstream mengarah ke alamat IP yang tidak publik.")


def _request_timeout(timeout_override=None) -> tuple[float, float]:
    timeout = timeout_override or _setting("HTTP_TIMEOUT", (3.05, 10))
    values = timeout if isinstance(timeout, (tuple, list)) else (timeout, timeout)
    if len(values) != 2:
        raise SafeHTTPError("Konfigurasi timeout HTTP tidak valid.")
    connect, read = (float(value) for value in values)
    if connect <= 0 or read <= 0:
        raise SafeHTTPError("Konfigurasi timeout HTTP harus positif.")
    return min(connect, 10), min(read, 10)


def _retry_after_seconds(value: str | None, maximum: float) -> float | None:
    if not value:
        return None
    try:
        delay = float(value)
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            delay = (retry_at - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    return min(max(delay, 0), maximum)


def _read_bounded(response, maximum: int) -> bytes:
    content_length = response.headers.get("Content-Length")
    if content_length:
        try:
            if int(content_length) > maximum:
                raise SafeHTTPError("Respons upstream melampaui batas ukuran.")
        except ValueError as error:
            raise SafeHTTPError("Header ukuran respons upstream tidak valid.") from error

    chunks = []
    total = 0
    try:
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > maximum:
                raise SafeHTTPError("Respons upstream melampaui batas ukuran.")
            chunks.append(chunk)
    except requests.RequestException as error:
        raise SafeHTTPError("Respons upstream terputus saat diunduh.") from error
    return b"".join(chunks)


def _reserve_aggregator_request(hostname: str, interval: float) -> None:
    if interval <= 0:
        return
    lock_key = f"aggregator:request-slot:{hostname}"
    lock_timeout = max(1, math.ceil(interval))
    while not cache.add(lock_key, True, timeout=lock_timeout):
        time.sleep(interval)


def safe_get(
    url: str,
    *,
    allowed_hosts: Collection[str],
    params: Mapping[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
    aggregator: bool = False,
    timeout: tuple[float, float] | None = None,
    max_retries: int | None = None,
    max_retry_after_seconds: float | None = None,
) -> HTTPResponse:
    """Fetch an allowlisted public URL with bounded redirects, retries, and body size."""
    maximum_bytes = int(_setting("HTTP_MAX_RESPONSE_BYTES", 2 * 1024 * 1024))
    maximum_redirects = min(int(_setting("HTTP_MAX_REDIRECTS", 3)), 3)
    retries = max(
        int(
            _setting("HTTP_MAX_RETRIES", 2)
            if max_retries is None
            else max_retries
        ),
        0,
    )
    maximum_retry_after = float(
        _setting("HTTP_MAX_RETRY_AFTER_SECONDS", 10)
        if max_retry_after_seconds is None
        else max_retry_after_seconds
    )
    backoff = max(float(_setting("HTTP_RETRY_BACKOFF", 0.25)), 0)
    aggregator_min_interval = max(
        float(_setting("AGGREGATOR_MIN_REQUEST_INTERVAL_SECONDS", 1)), 0
    )
    if maximum_bytes <= 0 or maximum_redirects < 0:
        raise SafeHTTPError("Konfigurasi batas HTTP tidak valid.")

    request_headers = dict(headers or {})
    if aggregator:
        user_agent = str(_setting("AGGREGATOR_USER_AGENT", "")).strip()
        contact = str(_setting("AGGREGATOR_CONTACT_EMAIL", "")).strip()
        if not user_agent or not contact or contact not in user_agent:
            raise SafeHTTPError(
                "User-Agent agregator harus mencantumkan kontak yang terverifikasi."
            )
        request_headers["User-Agent"] = user_agent
    else:
        request_headers.setdefault(
            "User-Agent", str(_setting("HTTP_USER_AGENT", "NewsHub/1.0"))
        )

    request_timeout = _request_timeout(timeout)
    retry_statuses = {429, 503}
    redirect_statuses = {301, 302, 303, 307, 308}
    for attempt in range(retries + 1):
        current_url = url
        current_params = params
        for redirect_count in range(maximum_redirects + 1):
            parsed, hostname = _validate_url(current_url, allowed_hosts)
            _resolve_public_host(
                hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
            )
            if aggregator:
                _reserve_aggregator_request(hostname, aggregator_min_interval)
            try:
                response = requests.get(
                    current_url,
                    params=current_params,
                    headers=request_headers,
                    timeout=request_timeout,
                    allow_redirects=False,
                    stream=True,
                )
            except requests.RequestException as error:
                if attempt < retries:
                    retry_delay = backoff * (2**attempt)
                    if retry_delay > 0:
                        time.sleep(retry_delay)
                    break
                raise SafeHTTPError("Permintaan ke upstream gagal.") from error

            current_params = None
            if response.status_code in redirect_statuses:
                location = response.headers.get("Location")
                response.close()
                if not location:
                    raise SafeHTTPError("Redirect upstream tidak memiliki tujuan.")
                if redirect_count == maximum_redirects:
                    raise SafeHTTPError("Jumlah redirect upstream melampaui batas.")
                current_url = urljoin(current_url, location)
                continue

            if response.status_code in retry_statuses and attempt < retries:
                delay = _retry_after_seconds(
                    response.headers.get("Retry-After"), maximum_retry_after
                )
                response.close()
                retry_delay = (
                    delay if delay is not None else backoff * (2**attempt)
                )
                if retry_delay > 0:
                    time.sleep(retry_delay)
                break

            try:
                content = _read_bounded(response, maximum_bytes)
                return HTTPResponse(
                    status_code=response.status_code,
                    url=response.url or current_url,
                    headers=dict(response.headers),
                    content=content,
                )
            finally:
                response.close()
        else:
            raise SafeHTTPError("Jumlah redirect upstream melampaui batas.")
    raise SafeHTTPError("Permintaan ke upstream gagal setelah beberapa percobaan.")
