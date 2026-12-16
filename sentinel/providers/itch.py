"""Discover itch.io sales through its documented RSS feed, then validate the official publisher page."""
from __future__ import annotations

import asyncio
import json
import re
from xml.etree import ElementTree

from sentinel.models import Candidate, Kind, utcnow
from .base import Http, ProviderError, date, description, edition, https_image, mapping, minor_amount, text
from .gamerpower import GamerPower, store_target


RSS = "https://itch.io/games/on-sale.xml"
SOURCE = "itch_store"
IMAGES = {"img.itch.zone", "img.itch.io"}
META_IMAGE = re.compile(r'<meta\s+property="og:image"\s+content="([^"]+)"', re.I)
PRODUCT_DATA = re.compile(r'<script\s+type="application/ld\+json"\s*>(.*?)</script>', re.S | re.I)
SALE_RATE = re.compile(r'<span\s+class="sale_rate"\s*>100%</span>', re.I)
ORIGINAL_PRICE = re.compile(r'<span\s+class="dollars original_price"\s*>\s*\$([0-9]+\.[0-9]{2})\s*</span>', re.I)


def rss_links(content: bytes) -> list[str]:
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", content, re.I):
        raise ProviderError("itch.io: RSS-Dokumenttyp nicht zulässig")
    try:
        channel = ElementTree.fromstring(content).find("channel")
    except ElementTree.ParseError as exc:
        raise ProviderError("itch.io: ungültiger RSS-Feed") from exc
    if channel is None:
        raise ProviderError("itch.io: RSS-Kanal fehlt")
    results = []
    for item in channel.findall("item"):
        target = store_target(item.findtext("link", ""))
        if target and target[0] == "itch" and item.findtext("discountpercent") == "100":
            results.append(target[2])
    return list(dict.fromkeys(results))


def parse_page(content: bytes, url: str, region: str) -> Candidate | None:
    target = store_target(url)
    if not target or target[0] != "itch":
        return None
    page = content.decode("utf-8", errors="replace")
    rate = SALE_RATE.search(page)
    original_match = ORIGINAL_PRICE.search(page)
    if not rate or not original_match:
        return None
    for script in PRODUCT_DATA.finditer(page):
        try:
            product = mapping(json.loads(script[1]))
        except ValueError:
            continue
        if product.get("@type") != "Product":
            continue
        offer = mapping(product.get("offers"))
        title, currency = text(product.get("name"))[:300], text(offer.get("priceCurrency")).upper()
        end = date(offer.get("priceValidUntil"))
        if currency != "USD" or not title or not end or end <= utcnow():
            return None
        original = minor_amount(original_match[1], currency)
        if minor_amount(offer.get("price"), currency) != 0 or not original:
            return None
        if re.search(r"\b(demo|prologue)\b", title, re.IGNORECASE):
            kind = Kind.DEMO
        else:
            kind = Kind.GIVEAWAY
        rating = text(mapping(product.get("aggregateRating")).get("ratingValue"))
        image = META_IMAGE.search(page)
        return Candidate(
            platform="itch", product_id=target[1], title=title, kind=kind,
            source=SOURCE, url=target[2], region=region, currency=currency, current_minor=0,
            original_minor=original, ends_at=end, official=True, explicit_promotion=True,
            edition=edition(title), description=description(product.get("description")),
            store_rating=f"{rating}/5" if re.fullmatch(r"(?:[0-4](?:\.[0-9]{1,2})?|5(?:\.0+)?)", rating) else None,
            image_url=https_image(image[1], IMAGES) if image else None,
        )
    return None


class Itch:
    name = SOURCE
    platforms = ("itch",)
    min_interval = 900

    def __init__(self, http: Http, gamerpower: GamerPower):
        self.http = http
        self.gamerpower = gamerpower

    async def fetch(self, region: str, currency: str) -> list[Candidate]:
        links = rss_links(await self.http.request(RSS, max_bytes=450_000))
        try:
            links = [url for _id, _title, platform, _product_id, url, kind in await self.gamerpower.links()
                      if platform == "itch" and kind == Kind.GIVEAWAY] + links
        except ProviderError:
            # The documented RSS feed remains usable when independent discovery fails.
            pass
        results = await asyncio.gather(*(self.product(url, region) for url in list(dict.fromkeys(links))[:12]))
        return [result for result in results if result]

    async def product(self, url: str, region: str) -> Candidate | None:
        try:
            content = await self.http.request(url, max_bytes=650_000)
        except ProviderError as exc:
            if exc.status in {403, 404, 410}:
                return None
            raise
        return parse_page(content, url, region)
