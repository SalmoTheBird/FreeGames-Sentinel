"""Read GOG's regional, price-sorted public catalog."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit

from sentinel.models import Candidate, Kind
from .base import Http, ProviderError, description, edition, https_image, integer, mapping, minor_amount, objects, safe_slug, sequence, text


CATALOG = "https://catalog.gog.com/v1/catalog"
PRODUCTS = "https://api.gog.com/products/"
IMAGE_HOSTS = {"images-1.gog.com", "images-2.gog.com", "images-3.gog.com", "images-4.gog.com", "images.gog-statics.com"}


def store_link(row: dict) -> tuple[str | None, str | None]:
    try:
        link = urlsplit(text(row.get("storeLink")))
    except ValueError:
        return None, None
    match = re.fullmatch(r"/(?:[a-z]{2}/)?(?:game|dlc)/([a-z0-9_-]+)/?", link.path)
    slug = safe_slug(row.get("slug"))
    if link.scheme != "https" or link.netloc not in {"www.gog.com", "gog.com"} or not match or slug != match[1]:
        return None, None
    return slug, f"https://www.gog.com{link.path}"


def parse_product(row: dict, region: str, source: str) -> Candidate | None:
    slug, url = store_link(row)
    title = text(row.get("title"))[:300]
    if not title or not slug or row.get("productState") != "default":
        return None
    available = {text(item).upper() for item in sequence(row.get("availableCountries"))}
    blocked = {text(item).upper() for item in sequence(row.get("blockedCountries"))}
    if region in blocked or (available and region not in available):
        return None
    price = mapping(row.get("price"))
    final, base = mapping(price.get("finalMoney")), mapping(price.get("baseMoney"))
    currency = text(final.get("currency")).upper()
    if not re.fullmatch(r"[A-Z]{3}", currency) or currency != text(base.get("currency")).upper():
        return None
    actual, original = minor_amount(final.get("amount"), currency), minor_amount(base.get("amount"), currency)
    if actual != 0 or original is None:
        return None
    discount = text(price.get("discount")).lstrip("-")
    promotion = original > 0 and discount == "100%"
    if original > 0 and not promotion:
        return None
    tags = {text(tag.get("slug")) for tag in objects(row.get("tags"))}
    product_type = row.get("productType")
    if product_type == "dlc":
        kind = Kind.DLC
    elif product_type in {"game", "pack"}:
        if "demo" in tags or re.search(r"\b(?:demo|prologue)\b", title, re.IGNORECASE):
            kind = Kind.DEMO
        elif "trial" in tags or re.search(r"\bfree trial\b", title, re.IGNORECASE):
            kind = Kind.TRIAL
        else:
            kind = Kind.GIVEAWAY if promotion else Kind.F2P
    else:
        return None
    genre = ", ".join(label for item in objects(row.get("genres"))[:6] if (label := text(item.get("name"))))
    age_rating = " / ".join(
        " ".join(filter(None, (text(rating.get("name")), text(rating.get("ageRating")))))
        for rating in objects(row.get("ratings"))[:4] if text(rating.get("ageRating"))
    )
    os = {"windows": "Windows", "osx": "macOS", "linux": "Linux"}
    rating = integer(row.get("reviewsRating"))
    return Candidate(
        platform="gog", product_id=slug, title=title, kind=kind, source=source, url=url, region=region, currency=currency,
        current_minor=0, original_minor=original, official=True, explicit_promotion=promotion,
        image_url=https_image(row.get("coverHorizontal"), IMAGE_HOSTS),
        description=description(row.get("description")), genre=genre or None, edition=edition(title),
        os=[os[key] for key in sequence(row.get("operatingSystems")) if isinstance(key, str) and key in os],
        age_rating=age_rating or None,
        store_rating=f"{rating / 10:.1f}/5" if rating and rating <= 50 and integer(row.get("reviewsCount")) else None,
        region_notes=", ".join(sorted(blocked)) or None,
    )


class Gog:
    platforms = ("gog",)

    def __init__(self, http: Http, promotion: bool = True):
        self.http = http
        self.promotion = promotion
        self.name = "gog_catalog" if promotion else "gog_free_catalog"
        self.min_interval = 600 if promotion else 1800

    async def enrich(self, offer: Candidate, product_id: int) -> Candidate:
        try:
            product = await self.http.json(PRODUCTS + str(product_id), {"expand": "description"}, cache_seconds=7200)
        except ProviderError:
            return offer
        product = mapping(product)
        if product.get("slug") != offer.product_id:
            return offer
        lead = description(mapping(product.get("description")).get("lead"))
        return offer.model_copy(update={"description": lead or offer.description})

    async def fetch(self, region: str, currency: str) -> list[Candidate]:
        params = {
            "limit": "48", "countryCode": region, "locale": "en-US", "currencyCode": currency,
            "order": "asc:price", "productType": "in:game,pack,dlc",
        }
        if self.promotion:
            params["discounted"] = "eq:true"
        payload = mapping(await self.http.json(CATALOG, params))
        rows = payload.get("products")
        if not isinstance(rows, list) or (rows and not objects(rows)):
            raise ProviderError("GOG: Katalogliste fehlt oder ist ungültig")
        offers = []
        enrichable = []
        for row in objects(rows):
            offer = parse_product(row, region, self.name)
            if offer and offer.explicit_promotion == self.promotion:
                if self.promotion and len(enrichable) < 6 and (product_id := integer(row.get("id"))):
                    enrichable.append(self.enrich(offer, product_id))
                else:
                    offers.append(offer)
        return offers + await asyncio.gather(*enrichable)
