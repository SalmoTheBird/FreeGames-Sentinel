from collections import defaultdict
from datetime import datetime
from ipaddress import ip_address
import re
from urllib.parse import urlsplit

from sentinel.models import Candidate, Kind

MIN_CONFIDENCE = 80
STORE_DOMAINS = {
    "steam": ("steampowered.com",), "epic": ("epicgames.com",), "gog": ("gog.com",),
    "ubisoft": ("ubisoft.com",), "ea": ("ea.com",), "itch": ("itch.io",),
    "microsoft": ("microsoft.com",), "xbox": ("xbox.com", "microsoft.com"),
    "playstation": ("playstation.com",), "nintendo": ("nintendo.com", "nintendo.at", "nintendo.de"),
    "fanatical": ("fanatical.com",), "humble": ("humblebundle.com",),
    "prime": ("amazon.com", "amazon.de", "primegaming.com"),
}
PERIODIC = {Kind.KEEP, Kind.GIVEAWAY, Kind.WEEKEND}


def https_host(url: str) -> str | None:
    if any(ord(char) <= 32 or ord(char) == 127 for char in url) or "\\" in url:
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname
        if (parts.scheme != "https" or not host or parts.username is not None
                or parts.password is not None or parts.port not in (443, None)):
            return None
    except ValueError:
        return None
    try:
        ip_address(host)
    except ValueError:
        return host if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host) else None
    return None


def valid_store_link(candidate: Candidate) -> bool:
    host = https_host(candidate.url)
    parts = urlsplit(candidate.url) if host else None
    return bool(parts and parts.path.strip("/") and any(
        host == domain or host.endswith("." + domain)
        for domain in STORE_DOMAINS.get(candidate.platform, ())
    ))


def verify(candidates: list[Candidate], region: str, currency: str, now: datetime):
    groups = defaultdict(list)
    for candidate in candidates:
        if (candidate.region, candidate.currency) == (region, currency) and valid_store_link(candidate):
            # Keep each edition and store entitlement separate. Compare observations of one promotion.
            family = "promo" if candidate.kind in {Kind.KEEP, Kind.GIVEAWAY, Kind.UPCOMING} else candidate.kind
            future = bool(candidate.starts_at and candidate.starts_at > now)
            groups[(candidate.platform, candidate.product_id, family, future)].append(candidate)

    accepted = []
    vetoes = []
    for group in groups.values():
        fresh = [item for item in group if not item.ends_at or item.ends_at > now]
        if not fresh:
            continue
        official = [item for item in fresh if item.official]
        blockers = [item for item in official if not item.available or (
            item.current_minor is not None and item.current_minor > 0 and item.kind != Kind.SUBSCRIPTION)]
        if blockers:
            vetoes.extend(blockers)
            continue
        eligible = [item for item in fresh if item.available and
                    (item.current_minor == 0 or (item.kind == Kind.SUBSCRIPTION and item.current_minor is None))]
        if not eligible:
            continue
        # A store observation without a trustworthy zero price cannot validate a third-party price.
        official_eligible = [item for item in eligible if item.official]
        if official and not official_eligible:
            continue
        if len({item.kind for item in official_eligible}) > 1:
            continue
        chosen = max(official_eligible or eligible, key=lambda item: (
            item.explicit_promotion, item.ends_at is not None, item.original_minor or 0
        ))
        if not chosen.title.strip() or (chosen.ends_at and chosen.starts_at and chosen.ends_at <= chosen.starts_at):
            continue
        if chosen.kind in PERIODIC | {Kind.UPCOMING} and not chosen.explicit_promotion:
            continue
        # A confirmed upcoming offer must have an activation timestamp. Keep the actual kind when known.
        if chosen.kind == Kind.UPCOMING and (not chosen.starts_at or chosen.starts_at <= now):
            continue
        if chosen.kind in {Kind.KEEP, Kind.WEEKEND} and not chosen.ends_at:
            continue
        if bool(chosen.subscription) != (chosen.kind == Kind.SUBSCRIPTION):
            continue
        same = [item for item in eligible if item.kind == chosen.kind and
                (not item.ends_at or not chosen.ends_at or item.ends_at == chosen.ends_at)]
        sources = sorted({item.source for item in same})
        score = 82 if chosen.official else 55
        reasons = ["Preis und Verfügbarkeit im Store" if chosen.official else "Externe Preisbeobachtung"]
        if chosen.explicit_promotion:
            score += 5
            reasons.append("Angebotstyp durch Quelle belegt")
        if len(sources) > 1:
            score += 12
            reasons.append("Übereinstimmende Quellen")
        if len(same) != len(fresh):
            score -= 5
            reasons.append("Abweichende Angaben; Store priorisiert")
        if score < MIN_CONFIDENCE:
            continue
        image = chosen.image_url if chosen.image_url and https_host(chosen.image_url) else None
        accepted.append((chosen.model_copy(update={"image_url": image}), min(100, score), sources, reasons))
    return accepted, vetoes
