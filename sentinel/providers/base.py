"""Common HTTP transport and defensive parsers for public, read-only feeds."""
from __future__ import annotations

import asyncio
import json
import re
from collections import OrderedDict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from time import monotonic
from typing import Any, Protocol
from urllib.parse import urlsplit

import aiohttp

from sentinel.models import Candidate, utcnow


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, retry_after: float | None = None, status: int | None = None):
        super().__init__(message)
        self.retry_after = retry_after
        self.status = status


class Provider(Protocol):
    name: str
    platforms: tuple[str, ...]
    min_interval: int

    async def fetch(self, region: str, currency: str) -> list[Candidate]: ...


class Http:
    """Only registered publisher hosts receive requests. Redirects require explicit handling."""

    def __init__(self, session: aiohttp.ClientSession, hosts: set[str]):
        self.session = session
        self.hosts = hosts
        self.slots = asyncio.Semaphore(5)
        self.paused: dict[str, float] = {}
        self.cache: OrderedDict[tuple[str, tuple], tuple[float, Any]] = OrderedDict()

    async def request(self, url: str, params: dict | None = None, *, max_bytes: int = 2_500_000,
                      redirect_only: bool = False) -> bytes | str:
        parsed = urlsplit(url)
        host = parsed.hostname
        if (
            parsed.scheme != "https" or (host not in self.hosts and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}\.itch\.io", host or ""))
            or parsed.port is not None
            or parsed.username is not None or parsed.password is not None
        ):
            raise ProviderError("Nicht zugelassener Quellen-Host")
        for attempt in range(3):
            try:
                async with self.slots:
                    retry_after = self.paused.get(host, 0) - monotonic()
                    if retry_after > 0:
                        raise ProviderError("HTTP 429: Quelle pausiert", retry_after=retry_after, status=429)
                    async with self.session.get(
                        url, params=params, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=10)
                    ) as response:
                        code = response.status
                        if code == 429 or (code == 503 and "Retry-After" in response.headers):
                            delay = cooldown(response.headers.get("Retry-After"))
                            self.paused[host] = monotonic() + delay
                            raise ProviderError(f"HTTP {code}: Quelle pausiert", retry_after=delay, status=code)
                        if redirect_only and code in {301, 302, 303, 307, 308}:
                            return response.headers.get("Location", "")
                        if code != 200:
                            raise ProviderError(f"HTTP {code}", status=code)
                        if redirect_only:
                            return ""
                        body = bytearray()
                        async for block in response.content.iter_chunked(65536):
                            body.extend(block)
                            if len(body) > max_bytes:
                                raise ProviderError("Antwort über Größenlimit")
                        return bytes(body)
            except ProviderError as exc:
                if exc.status not in {500, 502, 503, 504} or exc.retry_after or attempt == 2:
                    raise
            except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError, TimeoutError) as exc:
                if attempt == 2:
                    raise ProviderError("Verbindung zur Quelle fehlgeschlagen") from exc
            await asyncio.sleep(0.35 * 2 ** attempt)
        raise AssertionError("HTTP retry loop terminated unexpectedly")

    async def json(self, url: str, params: dict | None = None, *, cache_seconds: int = 0) -> Any:
        key = (url, tuple(sorted((params or {}).items())))
        cached = self.cache.get(key)
        if cached and monotonic() < cached[0]:
            self.cache.move_to_end(key)
            return cached[1]
        try:
            result = json.loads(await self.request(url, params))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ProviderError("Ungültige JSON-Antwort") from exc
        if cache_seconds:
            self.cache[key] = (monotonic() + cache_seconds, result)
            self.cache.move_to_end(key)
            while len(self.cache) > 32:
                self.cache.popitem(last=False)
        return result


def cooldown(value: str | None) -> float:
    if value:
        try:
            return max(1, int(value))
        except ValueError:
            try:
                return max(1, (parsedate_to_datetime(value) - utcnow()).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    return 300


def mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def sequence(value: Any) -> list:
    return value if isinstance(value, list) else []


def objects(value: Any) -> list[dict]:
    return [item for item in sequence(value) if isinstance(item, dict)]


def text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def integer(value: Any) -> int | None:
    if type(value) is int and 0 <= value <= 10**12:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,12}", value):
        return int(value)
    return None


def minor_amount(value: Any, currency: str) -> int | None:
    unit_places = {"BHD": 3, "JOD": 3, "KWD": 3, "OMR": 3, "TND": 3, "CLP": 0, "JPY": 0, "KRW": 0, "VND": 0, "ISK": 0}
    amount = text(value).removeprefix("$")
    if not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,3})?", amount):
        return None
    try:
        amount_minor = Decimal(amount) * 10 ** unit_places.get(currency, 2)
        return int(amount_minor) if 0 <= amount_minor <= 1_000_000_000 and amount_minor == amount_minor.to_integral_value() else None
    except InvalidOperation:
        return None


def date(value: Any) -> datetime | None:
    source = text(value)
    if not source or len(source) > 64:
        return None
    try:
        parsed = datetime.fromisoformat(source.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(source)
        except (TypeError, ValueError, OverflowError):
            return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else None


def epoch(value: Any) -> datetime | None:
    timestamp = integer(value)
    if timestamp is None or not 1_000_000_000 <= timestamp <= 4_102_444_800:
        return None
    return datetime.fromtimestamp(timestamp, timezone.utc)


def safe_slug(value: Any) -> str | None:
    slug = text(value).lower()
    return slug if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,159}", slug) else None


def https_image(value: Any, exact_hosts: set[str]) -> str | None:
    link = text(value)
    if link.startswith("//"):
        link = "https:" + link
    try:
        parsed = urlsplit(link)
        if (len(link) <= 500 and parsed.scheme == "https" and parsed.hostname in exact_hosts
                and parsed.username is None and parsed.port is None):
            return link
    except ValueError:
        pass
    return None


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str):
        self.parts.append(data)


def description(value: Any, limit: int = 650) -> str | None:
    if not text(value):
        return None
    parser = PlainText()
    parser.feed(value[:6000])
    parser.close()
    return " ".join(" ".join(parser.parts).split())[:limit] or None


def edition(title: str) -> str | None:
    match = re.search(
        r"\b((?:Standard|Digital Deluxe|Deluxe|Ultimate|Premium|Gold|Complete|Definitive|Collector'?s|Special) Edition)\b",
        title, re.IGNORECASE
    )
    return match.group(1) if match else None
