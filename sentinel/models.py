from datetime import UTC, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


def utcnow() -> datetime:
    return datetime.now(UTC)


def stamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


class Kind(StrEnum):
    KEEP = "free_to_keep"
    WEEKEND = "free_weekend"
    TRIAL = "free_trial"
    F2P = "free_to_play"
    DLC = "free_dlc"
    DEMO = "free_demo"
    GIVEAWAY = "giveaway"
    SUBSCRIPTION = "subscription_reward"
    UPCOMING = "upcoming"


class Candidate(BaseModel):
    platform: str = Field(pattern=r"^[a-z0-9_]{1,32}$")
    product_id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=300)
    kind: Kind
    source: str = Field(min_length=1, max_length=90)
    url: str = Field(max_length=1800)
    region: str = Field(pattern=r"^[A-Z]{2}$")
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    current_minor: int | None = Field(default=None, ge=0, le=1_000_000_000)
    original_minor: int | None = Field(default=None, ge=0, le=1_000_000_000)
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    available: bool = True
    official: bool = False
    explicit_promotion: bool = False
    subscription: str | None = None
    image_url: str | None = None
    description: str | None = None
    genre: str | None = None
    edition: str | None = None
    age_rating: str | None = None
    store_rating: str | None = None
    os: list[str] = Field(default_factory=list)
    region_notes: str | None = None


class Offer(Candidate):
    id: int
    confidence: int
    checked_at: AwareDatetime
    first_seen: AwareDatetime
    withdrawn_at: AwareDatetime | None = None
    sources: list[str]
    reasons: list[str]


class GuildSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    guild_id: str
    channel_id: str | None = None
    role_id: str | None = None
    language: str = Field(default="de", pattern=r"^(de|en)$")
    region: str = Field(default="AT", pattern=r"^[A-Z]{2}$")
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    timezone: str = Field(default="Europe/Vienna", min_length=1, max_length=64)
    platforms: list[str] = Field(default_factory=lambda: ["steam", "epic", "gog"], max_length=25)
    kinds: list[Kind] = Field(default_factory=lambda: [Kind.KEEP, Kind.WEEKEND, Kind.GIVEAWAY],
                              max_length=9)
    notify_upcoming: bool = True
    notify_end24: bool = False
    notify_end1: bool = False
    notify_extended: bool = True
    mark_expired: bool = True
    weekly: bool = False
    reminders: bool = True
    design: str = Field(default="rich", pattern=r"^(rich|compact)$")
    blacklist: list[str] = Field(default_factory=list, max_length=100)
    enabled: bool = True

    @field_validator("guild_id", "channel_id", "role_id", mode="before")
    @classmethod
    def snowflake(cls, value):
        if value is None:
            return None
        value = str(value)
        if not value.isascii() or not value.isdecimal() or len(value) > 20 or not 0 < int(value) < 2**64:
            raise ValueError("Ungültige Discord-ID")
        return value

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (KeyError, ValueError) as error:
            raise ValueError("Ungültige IANA-Zeitzone") from error
        return value

    @field_validator("platforms")
    @classmethod
    def valid_platforms(cls, values):
        if any(not entry or len(entry) > 32 or not entry.isascii()
               or not entry.replace("_", "").isalnum() or entry.lower() != entry for entry in values):
            raise ValueError("Ungültige Plattform")
        return list(dict.fromkeys(values))

    @field_validator("blacklist")
    @classmethod
    def valid_blacklist(cls, values):
        if any(not entry.strip() or len(entry) > 100 for entry in values):
            raise ValueError("Sperrbegriffe müssen 1 bis 100 Zeichen enthalten")
        return list(dict.fromkeys(entry.strip().casefold() for entry in values))


class Event(BaseModel):
    id: int
    action: str
    guild_id: str | None
    user_id: str | None
    offer_id: int | None
    locale: str = "de"
    channel_id: str | None = None
    created_at: AwareDatetime
    attempts: int = 0
    uncertain: bool = False
    in_flight_at: AwareDatetime | None = None


class DeliveryError(Exception):
    def __init__(self, message: str, *, retryable: bool = True, uncertain: bool = False,
                 retry_after: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.uncertain = uncertain
        self.retry_after = retry_after
