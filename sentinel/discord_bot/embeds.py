from decimal import Decimal

import discord

from sentinel.models import GuildSettings, Offer, utcnow

from .text import ACTIONS, LOGOS, PLATFORMS, clean, clock, https_url, kind_name, platform_name, tr


def money(minor: int, currency: str, language: str) -> str:
    if currency in {"CLP", "ISK", "JPY", "KRW", "VND", "XAF", "XOF"}:
        places = 0
    elif currency in {"BHD", "JOD", "KWD", "OMR", "TND"}:
        places = 3
    else:
        places = 2
    amount = f"{Decimal(minor).scaleb(-places):,.{places}f}"
    if language == "de":
        amount = amount.translate(str.maketrans(",.", ".,"))
    return f"{amount} {'€' if currency == 'EUR' else currency}"


def marker(event_id: int) -> str:
    return f"FGS-{event_id:x}"


def event_nonce(event_id: int) -> str:
    return f"fgs-{event_id:x}"


def is_expired(offer: Offer) -> bool:
    return offer.withdrawn_at is not None or (
        offer.ends_at is not None and offer.ends_at <= utcnow()
    )


def offer_embed(
    offer: Offer,
    settings: GuildSettings,
    *,
    action: str | None = None,
    event_id: int | None = None,
    details: bool = False,
) -> discord.Embed:
    language = settings.language
    rich = settings.design == "rich" or details
    expired = action == "expired" or is_expired(offer)
    if expired:
        action = "expired"
    color = 0x667280 if expired else PLATFORMS.get(offer.platform, ("", 0x405F80))[1]
    label = kind_name(offer.kind, language)
    if action in ACTIONS:
        label = f"{tr(language, *ACTIONS[action])} · {label}"

    embed = discord.Embed(
        title=clean(offer.title, 250),
        url=https_url(offer.url),
        description=f"**{label}**",
        color=color,
        timestamp=offer.checked_at,
    )
    if logo := LOGOS.get(offer.platform):
        embed.set_author(name=platform_name(offer.platform), icon_url=logo)
    else:
        embed.set_author(name=platform_name(offer.platform))

    if rich and offer.description:
        embed.description += f"\n\n{clean(offer.description, 650)}"
    if cover := https_url(offer.image_url):
        if rich:
            embed.set_image(url=cover)
        else:
            embed.set_thumbnail(url=cover)

    if offer.current_minor is not None:
        current = money(offer.current_minor, offer.currency, language)
        shown_price = f"**{current}**"
        if offer.original_minor is not None and offer.original_minor > offer.current_minor:
            original = money(offer.original_minor, offer.currency, language)
            discount = (offer.original_minor - offer.current_minor) * 100 // offer.original_minor
            shown_price = f"~~{original}~~ → **{current}** · −{discount} %"
        price_label = tr(language, "Preis", "Price")
        if expired:
            price_label = tr(language, "Preis während der Aktion", "Price during the offer")
        embed.add_field(name=price_label, value=shown_price)

    if offer.starts_at and (offer.starts_at > utcnow() or details):
        start = discord.utils.format_dt(offer.starts_at, style="R")
        embed.add_field(
            name=tr(language, "Beginn", "Starts"),
            value=f"{start}\n{clock(offer.starts_at, settings.timezone)}",
        )
    if offer.ends_at:
        end = discord.utils.format_dt(offer.ends_at, style="R")
        embed.add_field(
            name=tr(language, "Angebotsende", "Offer ends"),
            value=f"{end}\n{clock(offer.ends_at, settings.timezone)}",
        )

    embed.add_field(
        name=tr(language, "Region", "Region"),
        value=clean(f"{offer.region} · {offer.region_notes}" if offer.region_notes else offer.region, 250),
    )
    if offer.subscription:
        embed.add_field(
            name=tr(language, "Abo erforderlich", "Subscription required"),
            value=clean(offer.subscription, 100),
        )
    if rich:
        for field, value in (
            ("Genre", offer.genre),
            ("Edition", offer.edition),
            (tr(language, "Store-Bewertung", "Store rating"), offer.store_rating),
            (tr(language, "Altersfreigabe", "Age rating"), offer.age_rating),
            (tr(language, "Betriebssysteme", "Operating systems"), ", ".join(offer.os)),
        ):
            if value:
                embed.add_field(name=field, value=clean(value, 160))
    if details:
        verified = f"{offer.confidence}/100"
        if offer.sources:
            verified += f" · {clean(', '.join(offer.sources), 180)}"
        if offer.reasons:
            verified += f"\n{clean(' · '.join(offer.reasons), 550)}"
        embed.add_field(
            name=tr(language, "Verifizierung", "Verification"),
            value=verified,
            inline=False,
        )
    footer = tr(language, "Zuletzt geprüft", "Last checked")
    if event_id is not None:
        footer += f" · {marker(event_id)}"
    embed.set_footer(text=footer)
    return embed


def test_embed(language: str) -> discord.Embed:
    return discord.Embed(
        title=tr(language, "Testnachricht · FreeGames Sentinel", "Test message · FreeGames Sentinel"),
        description=tr(
            language,
            "Der Bot kann in diesem Kanal Nachrichten und Embeds senden. Dies ist ein technischer Test.",
            "The bot can send messages and embeds in this channel. This is a technical test.",
        ),
        color=0x517CEF,
        timestamp=utcnow(),
    )
