import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sentinel.core.scanner import safe_error
from sentinel.models import DeliveryError, Kind, stamp, utcnow

LOG = logging.getLogger(__name__)


def matches(settings, offer):
    return (settings.enabled and offer.platform in settings.platforms
            and (offer.kind in settings.kinds or (offer.kind == Kind.UPCOMING and settings.notify_upcoming))
            and (settings.region, settings.currency) == (offer.region, offer.currency)
            and not any(word in offer.title.casefold() for word in settings.blacklist))


def ended(offer, now):
    return offer.withdrawn_at or (offer.ends_at and offer.ends_at <= now)


class Notifications:
    def __init__(self, repository, delivery=None):
        self.repo = repository
        self.delivery = delivery
        self.lock = asyncio.Lock()

    async def _plan(self, settings, now):
        if not settings.enabled or not settings.channel_id:
            return
        local = now.astimezone(ZoneInfo(settings.timezone))
        if settings.weekly and local.weekday() == 0 and local.hour >= 9:
            await self.repo.enqueue(f"{settings.guild_id}:weekly:{local.date()}", "weekly", settings, None, now)
        for offer in await self.repo.notification_offers(settings, now):
            key = f"{settings.guild_id}:{offer.id}"
            publication = await self.repo.publication(settings.guild_id, offer.id)
            if ended(offer, now):
                if publication and settings.mark_expired:
                    occurrence = stamp(offer.withdrawn_at or offer.ends_at)
                    await self.repo.enqueue(f"{key}:expired:{occurrence}", "expired", settings, offer.id, now)
                continue
            if not matches(settings, offer):
                continue
            if offer.starts_at and offer.starts_at > now:
                if settings.notify_upcoming and offer.starts_at <= now + timedelta(days=7):
                    await self.repo.enqueue(f"{key}:upcoming", "upcoming", settings, offer.id, now)
                continue
            if offer.kind == Kind.UPCOMING:
                continue
            if not publication:
                await self.repo.enqueue(f"{key}:new", "new", settings, offer.id, now)
                continue
            if settings.notify_extended:
                for change in await self.repo.extensions(offer.id, publication["created_at"]):
                    if offer.ends_at and change["current_end"] == stamp(offer.ends_at):
                        await self.repo.enqueue(f"{key}:extended:{change['id']}", "extended", settings, offer.id, now)
            if offer.ends_at:
                remaining = offer.ends_at - now
                if settings.notify_end1 and remaining <= timedelta(hours=1):
                    await self.repo.enqueue(f"{key}:end1:{stamp(offer.ends_at)}", "end1", settings, offer.id, now)
                elif settings.notify_end24 and timedelta(hours=1) < remaining <= timedelta(hours=24):
                    await self.repo.enqueue(f"{key}:end24:{stamp(offer.ends_at)}", "end24", settings, offer.id, now)

    async def _recheck(self, event, settings, offer, now):
        if event.action == "reminder":
            return bool(offer and not ended(offer, now) and now - event.created_at < timedelta(hours=24))
        if not settings or not settings.enabled or not settings.channel_id:
            return False
        if event.action == "weekly":
            return settings.weekly and now - event.created_at < timedelta(days=1)
        if not offer:
            return False
        if event.action == "expired":
            return settings.mark_expired and bool(ended(offer, now))
        if ended(offer, now) or not matches(settings, offer):
            return False
        if event.action == "upcoming":
            return settings.notify_upcoming and bool(offer.starts_at and offer.starts_at > now)
        if offer.starts_at and offer.starts_at > now:
            return False
        if event.action in {"end1", "end24"}:
            threshold = timedelta(hours=1 if event.action == "end1" else 24)
            return (getattr(settings, "notify_" + event.action) and offer.ends_at
                    and offer.ends_at - now <= threshold
                    and (event.action == "end1" or offer.ends_at - now > timedelta(hours=1)))
        if event.action == "extended":
            return settings.notify_extended and now - event.created_at < timedelta(days=1)
        freshness = timedelta(minutes=30) if offer.kind == Kind.GIVEAWAY and not offer.ends_at else timedelta(hours=6)
        return now - offer.checked_at < freshness

    async def _send(self, event, settings, offer, now):
        if event.action == "reminder":
            await self.delivery.remind(event, offer)
            return None
        if event.action == "expired":
            publication = await self.repo.publication(event.guild_id, event.offer_id)
            if publication:
                await self.delivery.edit_expired(event, settings, offer, publication)
            return None
        if event.action == "weekly":
            active = await self.repo.list_offers(region=settings.region, currency=settings.currency, limit=100)
            history = await self.repo.list_offers(status="history", region=settings.region,
                                                  currency=settings.currency, limit=100)
            summary = [item for item in active + history if matches(settings, item)
                       and item.first_seen >= now - timedelta(days=7)]
            if not summary:
                return None
            return await self.delivery.weekly(event, settings, summary)
        if event.action == "extended":
            publication = await self.repo.publication(event.guild_id, event.offer_id)
            reopen = getattr(self.delivery, "reopen", None)
            if publication and reopen:
                try:
                    await reopen(event, settings, offer, publication)
                except DeliveryError as error:
                    if error.retryable:
                        raise DeliveryError(str(error), retry_after=error.retry_after) from error
                    await self.repo.log("WARNING", "Discord", f"Ursprungsnachricht konnte nicht aktualisiert werden · {event.id}")
        return await self.delivery.publish(event, settings, offer)

    async def _process(self, event, now):
        settings = await self.repo.get_settings(event.guild_id) if event.guild_id else None
        offer = await self.repo.get_offer(event.offer_id) if event.offer_id else None
        if event.uncertain and event.action != "expired":
            recovered = None
            recover = getattr(self.delivery, "recover", None)
            if recover and (event.guild_id or event.user_id):
                try:
                    async with asyncio.timeout(20):
                        recovered = await recover(event, settings, offer)
                except Exception:
                    LOG.warning("Discord-Nachrichtenabgleich fehlgeschlagen (Vorgang %s)", event.id)
            if recovered:
                await self.repo.finish(event, "sent", message_id=recovered[0], channel_id=recovered[1])
                return
            if (not event.in_flight_at or now - event.in_flight_at > timedelta(seconds=45)
                    or not await self._recheck(event, settings, offer, now)):
                await self.repo.finish(event, "review", error="Discord-Versandstatus unklar")
                await self.repo.log("ERROR", "Discord", f"Manueller Nachrichtenabgleich nötig · Vorgang {event.id}")
                return
        if not await self._recheck(event, settings, offer, now):
            # This eligibility loss can be temporary. Delete only before any remote send.
            if not event.uncertain:
                await self.repo.cancel(event)
            else:
                await self.repo.finish(event, "obsolete")
            return
        try:
            async with asyncio.timeout(30):
                result = await self._send(event, settings, offer, now)
        except Exception as error:
            issue = error if isinstance(error, DeliveryError) else DeliveryError(safe_error(error), uncertain=True)
            unclear = issue.uncertain or event.uncertain
            if event.action == "expired":
                unclear = False  # Editing the same message to the same content is idempotent.
            retry = (unclear or issue.retryable) and event.attempts < 6
            delay = issue.retry_after or min(900, (3 if unclear else 10) * 2 ** (event.attempts - 1))
            await self.repo.finish(
                event, "pending" if retry else "review" if unclear else "failed",
                error=safe_error(issue), due_at=utcnow() + timedelta(seconds=delay), uncertain=unclear,
            )
            level = "WARNING" if retry else "ERROR"
            await self.repo.log(level, "Discord", f"{event.action} · Vorgang {event.id} · {safe_error(issue)}")
        else:
            await self.repo.finish(event, "sent", message_id=result[0] if result else None,
                                   channel_id=result[1] if result else None)

    async def tick(self, *, connected: bool, now: datetime | None = None):
        if self.lock.locked():
            return
        async with self.lock:
            now = now or utcnow()
            if self.delivery is None:
                return
            for settings in await self.repo.list_settings():
                await self._plan(settings, now)
            await self.repo.queue_reminders(now)
            if connected:
                for _ in range(25):
                    event = await self.repo.claim(now)
                    if not event:
                        break
                    await self._process(event, now)
