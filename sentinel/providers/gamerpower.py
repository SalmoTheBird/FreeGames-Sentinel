"""Independent, attribution-required corroboration. A listing never establishes eligibility alone."""
from __future__ import annotations

import asyncio
import re
from time import monotonic
from urllib.parse import urlsplit

from sentinel.models import Candidate, Kind, utcnow
from .base import Http, ProviderError, date, objects, text


FEED = "https://www.gamerpower.com/api/giveaways"
ATTRIBUTION = "https://www.gamerpower.com/"
SOURCE = "gamerpower"
NAMES = {"steam": "steam", "epic games store": "epic", "gog": "gog", "itch.io": "itch"}


def store_target(link: str) -> tuple[str, str, str] | None:
    try:
        parts = urlsplit(link)
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.netloc:
        return None
    host = parts.netloc.lower()
    if host == "store.steampowered.com" and (match := re.fullmatch(r"/app/([0-9]{1,10})(?:/[^/]*)?/?", parts.path)):
        product_id = match[1]
        return "steam", product_id, f"https://{host}/app/{product_id}/"
    if host == "store.epicgames.com" and (match := re.fullmatch(r"/(?:[a-zA-Z-]{2,8}/)?p/([a-z0-9_-]{1,150})/?", parts.path)):
        return "epic", match[1], f"https://{host}/p/{match[1]}"
    if host in {"www.gog.com", "gog.com"} and (match := re.fullmatch(
        r"/(?:[a-z]{2}/)?(?:game|dlc)/([a-z0-9_-]{1,160})/?", parts.path
    )):
        return "gog", match[1], f"https://{host}{parts.path}"
    if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}\.itch\.io", host) and (match := re.fullmatch(
        r"/([a-z0-9][a-z0-9_-]{0,128})/?", parts.path
    )):
        creator = host.split(".")[0]
        return "itch", f"{creator}/{match[1]}", f"https://{host}/{match[1]}"
    return None


class GamerPower:
    name = SOURCE
    platforms = ("steam", "epic", "gog", "itch")
    min_interval = 900

    def __init__(self, http: Http):
        self.http = http
        self.lock = asyncio.Lock()
        self.cached: list[tuple[int, str, str, str, str, Kind]] = []
        self.cache_until = 0.0

    async def links(self) -> list[tuple[int, str, str, str, str, Kind]]:
        async with self.lock:
            if monotonic() < self.cache_until:
                return self.cached
            try:
                payload = await self.http.json(FEED)
            except ProviderError as exc:
                if exc.status == 201:
                    payload = []
                else:
                    raise
            if not isinstance(payload, list) or (payload and not objects(payload)):
                raise ProviderError("GamerPower: Angebotsliste fehlt oder ist ungültig")
            entries = []
            for row in objects(payload):
                entry = self.entry(row)
                if entry:
                    entries.append(entry)
            results = []
            for item_id, title, permitted_platforms, kind, url in entries[:28]:
                try:
                    location = await self.http.request(url, redirect_only=True)
                except ProviderError as exc:
                    if exc.status in {403, 404, 410}:
                        continue
                    raise
                target = store_target(location) if isinstance(location, str) else None
                if target is None or target[0] not in permitted_platforms:
                    continue
                platform, product_id, official_link = target
                selected_kind = Kind.GIVEAWAY if kind == Kind.KEEP and platform in {"gog", "itch"} else kind
                results.append((item_id, title, platform, product_id, official_link, selected_kind))
                # The redirect service is separate from the documented API. Keep lookups spread out.
                await asyncio.sleep(0.13)
            self.cached = results
            self.cache_until = monotonic() + 600
            return results

    @staticmethod
    def entry(row: dict):
        title = text(row.get("title"))[:300]
        row_id = row.get("id")
        end = text(row.get("end_date"))
        platforms = {NAMES[name] for part in text(row.get("platforms")).split(",")
                     if (name := part.strip().lower()) in NAMES}
        category = text(row.get("type")).lower()
        link = text(row.get("open_giveaway_url"))
        if (
            row.get("status") != "Active" or type(row_id) is not int or row_id <= 0 or not title
            or not platforms or category not in {"game", "dlc"} or
            not re.fullmatch(r"https://www\.gamerpower\.com/open/[a-zA-Z0-9_-]{1,160}/?", link)
        ):
            return None
        # The API does not specify the timestamp timezone. Use it only to reject clearly old rows.
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", end):
            return None
        end_utc = date(end + "+00:00")
        if end_utc is None or (utcnow() - end_utc).total_seconds() > 86400:
            return None
        kind = Kind.KEEP if category == "game" else Kind.DLC
        return row_id, title, platforms, kind, link

    async def fetch(self, region: str, currency: str) -> list[Candidate]:
        return [Candidate(
            platform=platform, product_id=product_id, title=title, kind=kind, source=self.name,
            url=url, region=region, currency=currency, current_minor=0, explicit_promotion=True,
        ) for _id, title, platform, product_id, url, kind in await self.links()]
