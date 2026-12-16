import re
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import discord


PLATFORMS = {
    "steam": ("Steam", 0x1B3654),
    "epic": ("Epic Games Store", 0x292929),
    "gog": ("GOG", 0x793DB8),
    "ubisoft": ("Ubisoft Connect", 0x277DC9),
    "ea": ("EA App", 0xDF6653),
    "itch": ("itch.io", 0xE9606D),
    "itchio": ("itch.io", 0xE9606D),
    "microsoft": ("Microsoft Store", 0x278AB5),
    "xbox": ("Xbox", 0x19883C),
    "playstation": ("PlayStation Store", 0x2353CE),
    "nintendo": ("Nintendo eShop", 0xE60012),
    "fanatical": ("Fanatical", 0xE97B13),
    "humble": ("Humble Bundle", 0xBD302B),
    "prime": ("Prime Gaming", 0x42A7E2),
}

KINDS = {
    "free_to_keep": ("Dauerhaft behalten", "Free to keep"),
    "free_weekend": ("Gratis-Wochenende", "Free weekend"),
    "free_trial": ("Gratis-Testversion", "Free trial"),
    "free_to_play": ("Free-to-play", "Free to play"),
    "free_dlc": ("Gratis-DLC", "Free DLC"),
    "free_demo": ("Gratis-Demo", "Free demo"),
    "giveaway": ("Gratis-Aktion", "Giveaway"),
    "subscription_reward": ("Abo-Vorteil", "Subscription reward"),
    "upcoming": ("Demnächst", "Upcoming"),
}

ACTIONS = {
    "new": ("Neu verfügbar", "Now available"),
    "upcoming": ("Demnächst verfügbar", "Available soon"),
    "end24": ("Endet innerhalb von 24 Stunden", "Ends within 24 hours"),
    "end1": ("Endet innerhalb einer Stunde", "Ends within an hour"),
    "extended": ("Aktion verlängert", "Offer extended"),
    "expired": ("Abgelaufen", "Expired"),
    "reminder": ("Deine Spielerinnerung", "Your game reminder"),
    "weekly": ("Gratis-Spiele dieser Woche", "This week's free games"),
}

# Store-owned assets. Use the store name as the text label independently of the icon.
LOGOS = {
    "steam": "https://store.steampowered.com/apple-touch-icon.png",
    "epic": "https://static-assets-prod.epicgames.com/epic-store/static/favicon.ico",
    "gog": "https://www.gog.com/favicon.ico",
}


def tr(language: str, german: str, english: str) -> str:
    return english if language == "en" else german


def platform_name(platform: str) -> str:
    return PLATFORMS.get(platform, (platform, 0x466B82))[0]


def kind_name(kind: str, language: str) -> str:
    return tr(language, *KINDS.get(kind, (kind, kind)))


def clean(value: object, limit: int = 1024) -> str:
    raw = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value)).strip()
    escaped = discord.utils.escape_markdown(discord.utils.escape_mentions(raw))
    return f"{escaped[:limit - 1]}…" if len(escaped) > limit else escaped


def https_url(value: str | None) -> str | None:
    if not value or len(value) > 512 or re.search(r"[\x00-\x20<>()\\]", value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
            return value
    except ValueError:
        pass
    return None


def clock(value: datetime, timezone: str) -> str:
    return value.astimezone(ZoneInfo(timezone)).isoformat(sep=" ", timespec="minutes")
