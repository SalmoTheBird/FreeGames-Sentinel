"""Read the public Epic store free-game feed by market."""
from __future__ import annotations

import re

from sentinel.models import Candidate, Kind, utcnow
from .base import Http, ProviderError, date, description, edition, https_image, integer, mapping, objects, safe_slug, text


FEED = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
CONTENT = "https://store-content.ak.epicgames.com/api/en-US/content/products/"
IMAGES = {"cdn1.epicgames.com", "cdn2.unrealengine.com", "cdn1.unrealengine.com", "images.ctfassets.net"}
SOURCE = "epic_store"


def product_slug(row: dict) -> str | None:
    mappings = objects(row.get("offerMappings")) + objects(mapping(row.get("catalogNs")).get("mappings"))
    choices = [item.get("pageSlug") for item in mappings if item.get("pageType") == "productHome"]
    choices.extend([row.get("productSlug")])
    for choice in choices:
        valid = safe_slug(choice)
        if valid and not valid.startswith(("mystery-", "mysterygame", "holidaysale-mystery")):
            return valid
    return None


def market_codes(value: object) -> set[str]:
    if isinstance(value, list):
        return {code.upper() for code in value if isinstance(code, str) and re.fullmatch(r"[a-zA-Z]{2}", code)}
    return {code.upper() for code in re.findall(r"\b[A-Za-z]{2}\b", text(value))}


def visible_in(region: str, data: dict) -> bool:
    allowed = market_codes(data.get("allowedCountries") or data.get("allowCountries"))
    blocked = market_codes(data.get("blockedCountries") or data.get("regionBlock"))
    return region not in blocked and (not allowed or region in allowed)


def is_vault(row: dict) -> bool:
    return row.get("offerType") == "OTHERS" and any(
        category.get("path") == "freegames/vaulted" for category in objects(row.get("categories"))
    )


def content_page(content: dict, slug: str, region: str) -> dict | None:
    root, _, suffix = slug.partition("--")
    if content.get("_slug") != root or not visible_in(region, content):
        return None
    target = suffix or "home"
    for page in objects(content.get("pages")):
        offer = mapping(page.get("offer"))
        if page.get("_slug") != target or offer.get("hasOffer") is not True:
            continue
        if not visible_in(region, page):
            return None
        restrictions = mapping(offer.get("regionRestrictions"))
        restricted = market_codes(restrictions.get("appliedCountries"))
        if restrictions.get("filterType") == "BLACKLIST" and region in restricted:
            return None
        if restrictions.get("filterType") == "WHITELIST" and region not in restricted:
            return None
        return page
    return None


def parse_element(row: dict, region: str, corroborating_page: dict | None = None) -> list[Candidate]:
    slug = product_slug(row)
    title = text(row.get("title"))[:300]
    if not slug or not title or row.get("status") != "ACTIVE" or not visible_in(region, row):
        return []
    categories = {text(item.get("path")).lower() for item in objects(row.get("categories"))}
    offer_type = text(row.get("offerType")).upper()
    if any("subscription" in p or p.startswith("consumables") for p in categories):
        return []
    if not any(path in {"games", "addons"} or path.startswith(("games/", "addons/")) for path in categories):
        return []
    if is_vault(row) and corroborating_page is None:
        return []
    if row.get("isCodeRedemptionOnly") is True and not is_vault(row):
        return []
    if offer_type == "ADD_ON" or any(p.startswith(("games/addons", "addons")) for p in categories):
        kind = Kind.DLC
    elif any("demo" in p for p in categories) or re.search(r"\bdemo\b", title, re.IGNORECASE):
        kind = Kind.DEMO
    elif any("trial" in p for p in categories) or re.search(r"\b(?:free trial|trial version)\b", title, re.IGNORECASE):
        kind = Kind.TRIAL
    elif offer_type in {"BASE_GAME", "EDITION", "BUNDLE"} or is_vault(row):
        kind = Kind.KEEP
    else:
        return []
    price = mapping(mapping(row.get("price")).get("totalPrice"))
    current, original = integer(price.get("discountPrice")), integer(price.get("originalPrice"))
    currency = text(price.get("currencyCode")).upper()
    if not re.fullmatch(r"[A-Z]{3}", currency) or (original is not None and original > 1_000_000_000):
        return []
    visuals = objects(row.get("keyImages"))
    image = next((img for name in ("OfferImageWide", "DieselStoreFrontWide", "OfferImageTall")
                  for visual in visuals if visual.get("type") == name
                  and (img := https_image(visual.get("url"), IMAGES))), None)
    promotions = mapping(row.get("promotions"))
    regions = market_codes(row.get("blockedCountries") or row.get("regionBlock"))
    systems = objects(mapping(mapping(mapping(corroborating_page).get("data")).get("requirements")).get("systems"))
    os = list(dict.fromkeys(system_type for system in systems
                            if (system_type := text(system.get("systemType")))))
    now = utcnow()
    results = []
    for group in ("promotionalOffers", "upcomingPromotionalOffers"):
        for collection in objects(promotions.get(group)):
            for event in objects(collection.get("promotionalOffers")):
                discount = mapping(event.get("discountSetting"))
                if discount.get("discountType") != "PERCENTAGE" or integer(discount.get("discountPercentage")) != 0:
                    continue
                start, end = date(event.get("startDate")), date(event.get("endDate"))
                if start is None or end is None or start >= end or end <= now:
                    continue
                if group == "promotionalOffers" and (start > now or current != 0):
                    continue
                if group == "upcomingPromotionalOffers" and start <= now:
                    continue
                if kind == Kind.KEEP and not original and not is_vault(row):
                    continue
                results.append(Candidate(
                    platform="epic", product_id=slug, title=title, kind=kind, source=SOURCE,
                    url=f"https://store.epicgames.com/p/{slug}", image_url=image, region=region, currency=currency,
                    current_minor=0, original_minor=original or None, starts_at=start, ends_at=end,
                    official=True, explicit_promotion=True, edition=edition(title), description=description(row.get("description")),
                    os=os, region_notes=", ".join(sorted(regions)) or None,
                ))
    return results


class Epic:
    name = SOURCE
    platforms = ("epic",)
    min_interval = 300

    def __init__(self, http: Http):
        self.http = http

    async def fetch(self, region: str, currency: str) -> list[Candidate]:
        payload = await self.http.json(FEED, {"locale": "en-US", "country": region, "allowCountries": region})
        data = mapping(mapping(mapping(payload).get("data")).get("Catalog"))
        rows = mapping(data.get("searchStore")).get("elements")
        if not isinstance(rows, list) or (rows and not objects(rows)):
            raise ProviderError("Epic: Angebotsliste fehlt oder ist ungültig")
        candidates = []
        # The vault may advertise a placeholder ahead of a reveal. Its display data is not a purchasable product.
        vaults = []
        for row in objects(rows):
            if is_vault(row):
                if slug := product_slug(row):
                    vaults.append((slug, row))
            else:
                candidates.extend(parse_element(row, region))
        errors = []
        for slug, row in vaults[:8]:
            try:
                content = await self.http.json(CONTENT + slug.split("--")[0], cache_seconds=300)
            except ProviderError as exc:
                if exc.status == 404:
                    continue
                errors.append(exc)
                continue
            candidates.extend(parse_element(row, region, content_page(mapping(content), slug, region)))
        if errors and not candidates:
            raise errors[0]
        return candidates
