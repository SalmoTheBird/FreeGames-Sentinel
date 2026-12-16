"""Synthetic source response fragments. Tests make no requests to external stores."""
import json
from datetime import timedelta

import pytest

from sentinel.models import Kind, utcnow
from sentinel.providers import PLATFORM_INFO, build_providers
from sentinel.providers.base import Http, ProviderError, cooldown, minor_amount
from sentinel.providers.epic import content_page, parse_element
from sentinel.providers.gamerpower import GamerPower, store_target
from sentinel.providers.gog import parse_product
from sentinel.providers.itch import parse_page, rss_links
from sentinel.providers.steam import Steam, parse_item, search_ids, weekend_ids


def epic_payload(*, current=0, discount=0, future=False):
    now = utcnow()
    start = now + (timedelta(days=1) if future else -timedelta(days=1))
    row = {
        "title": "Synthetic Example – Deluxe Edition",
        "offerType": "EDITION",
        "status": "ACTIVE",
        "isCodeRedemptionOnly": False,
        "productSlug": "synthetic-example--deluxe-edition",
        "price": {"totalPrice": {"discountPrice": current, "originalPrice": 1500, "currencyCode": "EUR"}},
        "categories": [{"path": "games/edition"}],
        "promotions": {("upcomingPromotionalOffers" if future else "promotionalOffers"): [{
            "promotionalOffers": [{
                "startDate": start.isoformat(), "endDate": (now + timedelta(days=4)).isoformat(),
                "discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": discount},
            }],
        }]},
    }
    return row


def test_epic_only_official_zero_and_full_promotion():
    offer, = parse_element(epic_payload(), "AT")
    assert offer.current_minor == 0
    assert offer.original_minor == 1500
    assert offer.kind == Kind.KEEP
    assert offer.edition == "Deluxe Edition"
    assert not parse_element(epic_payload(current=1), "AT")
    assert not parse_element(epic_payload(discount=20), "AT")
    blocked = epic_payload()
    blocked["blockedCountries"] = ["AT"]
    assert not parse_element(blocked, "AT")


def test_epic_paid_at_present_can_be_free_in_confirmed_future():
    offer, = parse_element(epic_payload(current=1500, future=True), "AT")
    assert offer.starts_at > utcnow()
    assert offer.kind == Kind.KEEP


def test_vault_requires_a_revealed_region_eligible_product():
    row = epic_payload()
    row.update({
        "title": "Synthetic Vault – Deluxe Edition", "offerType": "OTHERS", "isCodeRedemptionOnly": True,
        "categories": [{"path": "games"}, {"path": "freegames/vaulted"}],
        "price": {"totalPrice": {"discountPrice": 0, "originalPrice": 0, "currencyCode": "EUR"}},
    })
    content = {"_slug": "synthetic-example", "pages": [{
        "_slug": "deluxe-edition", "offer": {"hasOffer": True,
            "regionRestrictions": {"filterType": "BLACKLIST", "appliedCountries": "US, BY"}},
    }]}
    assert not parse_element(row, "AT")
    match = content_page(content, row["productSlug"], "AT")
    assert parse_element(row, "AT", match)[0].original_minor is None
    assert content_page(content, row["productSlug"], "US") is None
    row["productSlug"] = "[]"
    assert not parse_element(row, "AT", match)


def test_epic_non_game_consumables_arent_keep():
    row = epic_payload()
    row["categories"] = [{"path": "games"}, {"path": "consumables/currency"}]
    assert not parse_element(row, "AT")


def steam_payload(kind=0):
    return {
        "name": "Synthetic Steam Test", "appid": 123, "type": kind, "success": 1, "item_type": 0, "visible": True,
        "is_free_temporarily": True,
        "best_purchase_option": {
            "final_price_in_cents": "0", "original_price_in_cents": "999",
            "formatted_original_price": "9,99€", "is_free_to_keep": True,
            "free_to_keep_ends": int((utcnow() + timedelta(days=2)).timestamp()),
        },
        "platforms": {"windows": True, "linux": True},
    }


def test_steam_distinguishes_dlc_and_explicit_keep():
    assert parse_item(steam_payload(), "AT", "EUR", "steam_store").kind == Kind.KEEP
    dlc = parse_item(steam_payload(4), "AT", "EUR", "steam_store")
    assert dlc.kind == Kind.DLC
    assert dlc.os == ["Windows", "Linux"]
    assert dlc.ends_at > utcnow()
    paid = steam_payload()
    paid["best_purchase_option"]["final_price_in_cents"] = "1"
    assert parse_item(paid, "AT", "EUR", "steam_store") is None
    denied = steam_payload()
    denied["unvailable_for_country_restriction"] = True
    assert parse_item(denied, "AT", "EUR", "steam_store") is None


def test_steam_preserves_paid_license_price_during_play_only_window():
    row = steam_payload()
    row["best_purchase_option"] = {"original_price_in_cents": "999", "formatted_original_price": "9,99€",
                                   "final_price_in_cents": "699"}
    row["free_weekend"] = {"start_time": int((utcnow() - timedelta(hours=2)).timestamp()),
                           "end_time": int((utcnow() + timedelta(hours=2)).timestamp())}
    offer = parse_item(row, "AT", "EUR", "steam_weekends")
    assert offer.kind == Kind.WEEKEND and offer.current_minor == 0 and offer.original_minor == 999


@pytest.mark.asyncio
async def test_steam_uses_app_details_only_as_metadata():
    class AppDetails:
        async def json(self, _url, params, *, cache_seconds):
            assert params["cc"] == "AT" and cache_seconds > 0
            return {"123": {"data": {"steam_appid": 123, "genres": [{"description": "Strategy"}],
                                     "price_overview": {"final": 999}}}}

    offer = parse_item(steam_payload(), "AT", "EUR", "steam_store")
    enriched = await Steam(AppDetails()).enrich(offer, "AT")
    assert enriched.genre == "Strategy"
    assert enriched.current_minor == 0
    assert enriched.ends_at == offer.ends_at


def test_steam_discovery_reads_current_structures():
    payload = {"success": 1, "results_html": '<a class="search_result_row" data-ds-itemkey="App_10"></a>'
                                           '<a class="search_result_row" data-ds-itemkey="Sub_42"></a>'}
    assert search_ids(payload) == [10]
    hydration = {"queries": [{"state": {"data": {"appid": 13, "free_weekend": {"start_time": 1}}}}]}
    html = '<script>bootstrap({"queryData": ' + json.dumps(json.dumps(hydration)) + '})</script>'
    assert weekend_ids(html) == [13]
    with pytest.raises(ProviderError, match="Suchantwort"):
        search_ids({"success": 0})
    with pytest.raises(ProviderError, match="Aktionsseite"):
        weekend_ids("<html>misconfigured</html>")


def gog_payload(amount="0.00", original="9.99", discount="-100%", product_type="game"):
    return {
        "title": "Synthetic GOG Example", "slug": "synthetic_gog_example",
        "storeLink": "https://www.gog.com/en/game/synthetic_gog_example", "productType": product_type,
        "productState": "default",
        "price": {"discount": discount, "finalMoney": {"amount": amount, "currency": "EUR"},
                  "baseMoney": {"amount": original, "currency": "EUR"}},
    }


def test_gog_zero_precisely_and_catalog_types():
    result = parse_product(gog_payload(), "AT", "gog_catalog")
    assert result.kind == Kind.GIVEAWAY and result.original_minor == 999
    assert parse_product(gog_payload(original="0.00", discount=None), "AT", "gog_free_catalog").kind == Kind.F2P
    assert parse_product(gog_payload(product_type="dlc"), "AT", "gog_catalog").kind == Kind.DLC
    assert parse_product(gog_payload(amount="0.01"), "AT", "gog_catalog") is None
    assert parse_product(gog_payload(discount="-99%"), "AT", "gog_catalog") is None
    assert parse_product(gog_payload(amount="0.001"), "AT", "gog_catalog") is None
    wrong_link = gog_payload()
    wrong_link["storeLink"] = "https://www.gog.com.invalid/en/game/synthetic_gog_example"
    assert parse_product(wrong_link, "AT", "gog_catalog") is None
    blocked = gog_payload()
    blocked["availableCountries"] = ["GB"]
    assert parse_product(blocked, "AT", "gog_catalog") is None


def test_itch_rss_and_structured_product_validate_separately():
    url = "https://synthetic-creator.itch.io/synthetic-game"
    xml = f"<rss><channel><item><link>{url}</link><discountpercent>100</discountpercent></item></channel></rss>"
    assert rss_links(xml.encode()) == [url]
    with pytest.raises(ProviderError, match="RSS"):
        rss_links(b'<!DOCTYPE rss><rss/>')
    product = {"@type": "Product", "name": "Synthetic Product", "offers": {
        "price": "0.00", "priceCurrency": "USD", "priceValidUntil": (utcnow() + timedelta(days=2)).isoformat()
    }}
    def page() -> bytes:
        return (f'<script type="application/ld+json">{json.dumps(product)}</script>'
                '<span class="sale_rate">100%</span><span class="dollars original_price">$1.99</span>').encode()
    validated = parse_page(page(), url, "AT")
    assert (validated.kind, validated.product_id, validated.original_minor) == (Kind.GIVEAWAY, "synthetic-creator/synthetic-game", 199)
    product["offers"]["price"] = "0.01"
    assert parse_page(page(), url, "AT") is None


def test_secondary_resolves_only_canonical_platform_product_paths():
    assert store_target("https://store.steampowered.com/app/123/Name/?utm_source=test") == (
        "steam", "123", "https://store.steampowered.com/app/123/",
    )
    assert store_target("https://store.epicgames.com/p/thing--deluxe-edition")[1] == "thing--deluxe-edition"
    assert store_target("https://x.itch.io.example.com/file") is None
    assert store_target("https://127.0.0.1") is None
    assert store_target("https://www.gog.com/giveaway/claim") is None
    assert store_target("https://www.gog.com@evil.example/game/product") is None
    assert GamerPower.entry({"status": "Active", "open_giveaway_url": "https://example.com/claim"}) is None


class ThrottledResponse:
    status = 429
    headers = {"Retry-After": "123"}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


class ThrottledSession:
    count = 0

    def get(self, *_args, **kwargs):
        self.count += 1
        assert kwargs["allow_redirects"] is False
        return ThrottledResponse()


@pytest.mark.asyncio
async def test_http_rate_limit_pauses_requests_and_blocks_untrusted_hosts():
    session = ThrottledSession()
    client = Http(session, {"example.com"})
    with pytest.raises(ProviderError) as first:
        await client.request("https://example.com/test")
    assert first.value.retry_after == 123
    with pytest.raises(ProviderError) as next_request:
        await client.request("https://example.com/second")
    assert 0 < next_request.value.retry_after <= 123
    with pytest.raises(ProviderError, match="Quellen-Host"):
        await client.request("https://example.com@127.0.0.1/private")
    assert session.count == 1


def test_provider_registry_and_money_validation():
    active = {platform for provider in build_providers(None) for platform in provider.platforms}
    assert active == {"steam", "epic", "gog", "itch"}
    assert all(PLATFORM_INFO[platform]["status"] == "supported" for platform in active)
    assert PLATFORM_INFO["prime"]["status"] == "unavailable"
    assert cooldown("invalid") == 300
    assert minor_amount("0.001", "EUR") is None
    assert minor_amount("1.234", "KWD") == 1234
    assert minor_amount("124", "JPY") == 124
