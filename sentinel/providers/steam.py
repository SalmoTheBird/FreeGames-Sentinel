"""Steam's public search, Specials page, and regional StoreBrowse item data."""
from __future__ import annotations

import asyncio
import json
import re
from html.parser import HTMLParser

from sentinel.models import Candidate, Kind, utcnow
from .base import Http, ProviderError, description, edition, epoch, integer, mapping, objects, text


SEARCH = "https://store.steampowered.com/search/results/"
SPECIALS = "https://store.steampowered.com/specials/"
DETAILS = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
APP_DETAILS = "https://store.steampowered.com/api/appdetails"
IMAGE_HOST = "https://shared.fastly.steamstatic.com/store_item_assets/"
PRODUCT_TYPES = {0: Kind.F2P, 1: Kind.DEMO, 4: Kind.DLC}
CURRENCY_MARKERS = {
    "EUR": ("€",), "GBP": ("£",), "CHF": ("CHF",), "PLN": ("zł", "PLN"), "NOK": ("kr", "NOK"),
    "SEK": ("kr", "SEK"), "DKK": ("kr", "DKK"), "USD": ("$",), "CAD": ("CDN$", "C$"),
    "AUD": ("A$", "AUD"), "NZD": ("NZ$", "NZD"), "BRL": ("R$",), "UAH": ("₴", "грн"),
    "JPY": ("¥", "円"), "KRW": ("₩",), "CNY": ("¥", "元"), "INR": ("₹",), "MXN": ("Mex$",),
}
LOCAL_CURRENCIES = {
    "US": "USD", "CA": "CAD", "AU": "AUD", "NZ": "NZD", "GB": "GBP", "CH": "CHF",
    "PL": "PLN", "NO": "NOK", "SE": "EUR", "DK": "EUR", "UA": "UAH", "BR": "BRL",
    "JP": "JPY", "KR": "KRW", "CN": "CNY", "IN": "INR", "MX": "MXN",
}


class SearchRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids: list[int] = []

    def handle_starttag(self, tag: str, attrs: list):
        if tag != "a":
            return
        attrs = dict(attrs)
        item_id = attrs.get("data-ds-itemkey", "")
        if (
            "search_result_row" in text(attrs.get("class")).split()
            and isinstance(item_id, str)
            and (match := re.fullmatch(r"App_([0-9]{1,10})", item_id))
        ):
            self.ids.append(int(match.group(1)))


def search_ids(payload: dict) -> list[int]:
    if not isinstance(payload.get("results_html"), str) or payload.get("success") not in {True, 1}:
        raise ProviderError("Steam: Suchantwort unvollständig")
    parser = SearchRows()
    parser.feed(payload["results_html"])
    parser.close()
    return list(dict.fromkeys(parser.ids))


def weekend_ids(page: str) -> list[int]:
    match = re.search(r'"queryData"\s*:\s*', page)
    if match is None:
        raise ProviderError("Steam: Angebotsdaten auf Aktionsseite fehlen")
    try:
        hydrated = json.loads(json.JSONDecoder().raw_decode(page, match.end())[0])
    except (ValueError, TypeError) as exc:
        raise ProviderError("Steam: Angebotsdaten auf Aktionsseite ungültig") from exc
    queries = mapping(hydrated).get("queries")
    if not isinstance(queries, list):
        raise ProviderError("Steam: keine Abfragedaten auf Aktionsseite")
    result = []
    for query in objects(queries):
        data = mapping(mapping(query.get("state")).get("data"))
        if data.get("free_weekend") and (appid := integer(data.get("appid"))):
            result.append(appid)
    return list(dict.fromkeys(result))


def price_currency(option: dict, region: str) -> str:
    formatted = text(option.get("formatted_original_price") or option.get("formatted_final_price"))
    preferred = LOCAL_CURRENCIES.get(region, "EUR")
    if "€" in formatted:
        return "EUR"
    if preferred == "USD" and ("$" in formatted and not any(marker in formatted for marker in ("R$", "C$", "A$", "NZ$", "CDN$", "Mex$"))):
        return "USD"
    if preferred != "USD" and any(marker in formatted for marker in CURRENCY_MARKERS.get(preferred, ())):
        return preferred
    return next((code for code, markers in CURRENCY_MARKERS.items()
                 if code not in {"USD", "JPY", "CNY", "NOK", "DKK", "SEK"}
                 and any(marker in formatted for marker in markers)), "")


def parse_item(item: dict, region: str, currency: str, source: str) -> Candidate | None:
    app_id = integer(item.get("appid"))
    title = text(item.get("name"))[:300]
    if (
        item.get("item_type") != 0 or item.get("success") != 1 or item.get("visible") is not True
        or item.get("unvailable_for_country_restriction") or item.get("unavailable_for_country_restriction")
        or item.get("is_coming_soon") or not app_id or not title
    ):
        return None
    kind = PRODUCT_TYPES.get(integer(item.get("type")))
    if kind is None:
        return None
    option = mapping(item.get("best_purchase_option"))
    actual_currency = price_currency(option, region)
    numeric_final = integer(option.get("final_price_in_cents"))
    if actual_currency and actual_currency not in {"JPY", "KRW"}:
        original = integer(option.get("original_price_in_cents"))
        current = numeric_final
    else:
        original = None
        current = numeric_final if option.get("is_free_to_keep") else None
    explicit = False
    start = end = None
    weekend = mapping(item.get("free_weekend"))
    free_end = epoch(option.get("free_to_keep_ends"))
    if option.get("is_free_to_keep") is True and current == 0 and free_end and not option.get("recurrence_info"):
        kind = Kind.KEEP if kind == Kind.F2P else kind
        end, explicit = free_end, True
    elif (kind == Kind.F2P and (start := epoch(weekend.get("start_time"))) and
          (end := epoch(weekend.get("end_time"))) and end > utcnow()):
        kind, current, explicit = Kind.WEEKEND, 0, True
    elif item.get("is_free") is True and not item.get("is_free_temporarily") and not weekend:
        if option.get("is_free_to_keep") or (numeric_final is not None and numeric_final > 0) or option.get("recurrence_info"):
            return None
        current = original = 0
    else:
        return None
    if original is not None and original > 1_000_000_000:
        original = None
    assets = mapping(item.get("assets"))
    image_path = text(assets.get("main_capsule") or assets.get("header"))
    image_template = text(assets.get("asset_url_format"))
    image = None
    if re.fullmatch(r"steam/apps/[0-9]+/\$\{FILENAME\}(?:\?t=[0-9]+)?", image_template) and (
        re.fullmatch(r"[a-zA-Z0-9/_-]+\.(?:jpg|jpeg|png|webp)", image_path)
    ):
        image = IMAGE_HOST + image_template.replace("${FILENAME}", image_path)
    reviews = mapping(mapping(item.get("reviews")).get("summary_filtered"))
    rating = mapping(item.get("game_rating"))
    platforms = mapping(item.get("platforms"))
    return Candidate(
        platform="steam", product_id=str(app_id), title=title, kind=kind, source=source,
        url=f"https://store.steampowered.com/app/{app_id}/", image_url=image, region=region,
        currency=actual_currency or currency, current_minor=current, original_minor=original,
        starts_at=start, ends_at=end, official=True, explicit_promotion=explicit, edition=edition(title),
        description=description(mapping(item.get("basic_info")).get("short_description")),
        os=[label for key, label in (("windows", "Windows"), ("mac", "macOS"), ("linux", "Linux"))
            if platforms.get(key) is True],
        age_rating=" ".join(filter(None, (text(rating.get("type")).upper(), text(rating.get("rating"))))) or None,
        store_rating=f"{reviews['percent_positive']} % positive" if integer(reviews.get("review_count"))
        and integer(reviews.get("percent_positive")) is not None else None,
    )


class Steam:
    platforms = ("steam",)

    def __init__(self, http: Http, mode: str = "promotion"):
        self.http = http
        self.mode = mode
        self.name = {"promotion": "steam_store", "weekend": "steam_weekends", "catalog": "steam_free_catalog"}[mode]
        self.min_interval = {"promotion": 300, "weekend": 900, "catalog": 1800}[mode]

    async def enrich(self, offer: Candidate, region: str) -> Candidate:
        try:
            response = await self.http.json(
                APP_DETAILS, {"appids": offer.product_id, "cc": region, "l": "english"}, cache_seconds=7200
            )
        except ProviderError:
            return offer
        data = mapping(mapping(mapping(response).get(offer.product_id)).get("data"))
        if str(data.get("steam_appid")) != offer.product_id:
            return offer
        genre = ", ".join(label for item in objects(data.get("genres"))[:6]
                          if (label := text(item.get("description"))) and label != "Free To Play")
        return offer.model_copy(update={"genre": genre or None})

    async def fetch(self, region: str, currency: str) -> list[Candidate]:
        if self.mode == "weekend":
            page = await self.http.request(SPECIALS, {"cc": region, "l": "english"})
            ids = weekend_ids(page.decode("utf-8", errors="replace"))[:32]
        else:
            params = {"maxprice": "free", "infinite": "1", "count": "24", "cc": region, "l": "english"}
            if self.mode == "promotion":
                params["specials"] = "1"
            else:
                params["sort_by"] = "Released_DESC"
            ids = search_ids(mapping(await self.http.json(SEARCH, params)))[:24]
        if not ids:
            return []
        query = {"ids": [{"appid": app_id} for app_id in ids], "context": {"country_code": region, "language": "english"},
                 "data_request": {"include_assets": True, "include_all_purchase_options": True, "include_basic_info": True,
                                  "include_ratings": True, "include_platforms": True, "include_reviews": True}}
        response = await self.http.json(DETAILS, {"input_json": json.dumps(query, separators=(",", ":"))})
        items = mapping(mapping(response).get("response")).get("store_items")
        if not isinstance(items, list):
            raise ProviderError("Steam: StoreBrowse-Produktliste fehlt")
        candidates = [parse_item(row, region, currency, self.name) for row in objects(items)
                      if integer(row.get("appid")) in ids]
        if self.mode == "weekend":
            accepted = [item for item in candidates if item and item.kind == Kind.WEEKEND]
        else:
            accepted = [item for item in candidates if item and item.explicit_promotion == (self.mode == "promotion")
                        and item.kind != Kind.WEEKEND]
        if self.mode == "catalog":
            return accepted
        return await asyncio.gather(*(self.enrich(item, region) for item in accepted[:6])) + accepted[6:]
