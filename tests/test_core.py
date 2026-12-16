"""Reproducible, synthetic store observations. Used only by pytest."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from main import restore
from sentinel.config import Config
from sentinel.core.engine import Engine
from sentinel.core.notifications import Notifications
from sentinel.core.verification import verify
from sentinel.database import Repository
from sentinel.models import Candidate, DeliveryError, Kind, utcnow


def synthetic(now, **patch):
    return Candidate.model_validate({
        "platform": "epic", "product_id": "test-fixture", "title": "[TESTDATEN] Beispielspiel",
        "kind": Kind.KEEP, "source": "official_fixture", "url": "https://store.epicgames.com/p/test-fixture",
        "region": "AT", "currency": "EUR", "official": True, "explicit_promotion": True,
        "current_minor": 0, "original_minor": 1999, "starts_at": now - timedelta(hours=2),
        "ends_at": now + timedelta(hours=23),
    } | patch)


async def store(repo, candidate, now):
    return await repo.upsert_offer(candidate, 90, [candidate.source], ["synthetic fixture"], now)


def test_validation_rejects_paid_location_link_expiry_and_subscription_confusion():
    now = utcnow()
    fixtures = [
        {"current_minor": 100}, {"available": False}, {"region": "DE"}, {"currency": "USD"},
        {"ends_at": now - timedelta(minutes=1)}, {"ends_at": None}, {"explicit_promotion": False},
        {"url": "https://epicgames.com.evil.example/p/fixture"},
        {"url": "https://store.epicgames.com:bad/p/fixture"},
        {"url": "https://someone@store.epicgames.com/p/fixture"},
        {"url": "https://127.0.0.1/p/fixture"}, {"subscription": "Premium"},
        {"official": False}, {"current_minor": None},
    ]
    for fields in fixtures:
        rows, _ = verify([synthetic(now, **fields)], "AT", "EUR", now)
        assert not rows, fields
    upcoming = synthetic(now, starts_at=now + timedelta(hours=1))
    assert verify([upcoming], "AT", "EUR", now)[0][0][0] == upcoming
    subscription = synthetic(now, kind=Kind.SUBSCRIPTION, current_minor=None, subscription="Prime")
    assert verify([subscription], "AT", "EUR", now)[0][0][0].kind == Kind.SUBSCRIPTION


def test_duplicates_conflicts_and_unrelated_edition():
    now = utcnow()
    candidate = synthetic(now)
    secondary = synthetic(now, official=False, source="independent", image_url="http://bad.example/image")
    edition = synthetic(now, product_id="fixture-deluxe", title="[TESTDATEN] Deluxe")
    accepted, vetoes = verify([candidate, secondary, edition], "AT", "EUR", now)
    assert len(accepted) == 2 and not vetoes
    _, score, sources, reasons = accepted[0]
    assert score >= 95 and sources == ["independent", "official_fixture"] and len(reasons) >= 2
    expensive = synthetic(now, source="store_price_fixture", current_minor=999)
    accepted, vetoes = verify([candidate, secondary, expensive], "AT", "EUR", now)
    assert not accepted and vetoes == [expensive]


class FixtureDelivery:
    def __init__(self):
        self.sent = []
        self.edits = []
        self.remote = {}
        self.denied = False

    async def publish(self, event, settings, offer):
        if self.denied:
            raise DeliveryError("Forbidden", retryable=False)
        result = (str(1000 + event.id), str(event.channel_id))
        self.remote[event.id] = result
        self.sent.append(event.action)
        return result

    async def recover(self, event, settings, offer):
        return self.remote.get(event.id)

    async def edit_expired(self, event, settings, offer, publication):
        self.edits.append(("expired", publication["message_id"]))

    async def reopen(self, event, settings, offer, publication):
        self.edits.append(("active", publication["message_id"]))

    async def remind(self, event, offer):
        self.sent.append(event.action)


async def test_history_extension_and_duplicate_prevention_after_restart(tmp_path):
    db_file = tmp_path / "test.sqlite3"
    now = utcnow()
    candidate = synthetic(now, ends_at=now + timedelta(minutes=10))
    delivery = FixtureDelivery()
    async with Repository(db_file) as repo:
        await repo.update_settings(201, {"channel_id": 301, "notify_end1": True})
        offer_id = await store(repo, candidate, now)
        assert offer_id == await store(repo, candidate, now)
        notifications = Notifications(repo, delivery)
        await notifications.tick(connected=True, now=now)
        await notifications.tick(connected=True, now=now + timedelta(seconds=5))
        await notifications.tick(connected=True, now=now + timedelta(seconds=10))
        assert delivery.sent == ["new", "end1"]
    async with Repository(db_file) as repo:
        notifications = Notifications(repo, delivery)
        expired = now + timedelta(minutes=11)
        await notifications.tick(connected=True, now=expired)
        await notifications.tick(connected=True, now=expired)
        history = await repo.list_offers(status="history", now=expired)
        assert [offer.id for offer in history] == [offer_id]
        assert len(delivery.edits) == 1
        extended = candidate.model_copy(update={"ends_at": now + timedelta(days=1)})
        assert (await store(repo, extended, expired)) == offer_id
        await notifications.tick(connected=True, now=expired)
        await notifications.tick(connected=True, now=expired)
        assert delivery.sent == ["new", "end1", "extended"]
        assert [state for state, _ in delivery.edits] == ["expired", "active"]
        assert (await repo.get_offer(offer_id)).ends_at == extended.ends_at
        assert not await repo.list_offers(status="history", now=expired)


async def test_denial_and_explicit_safe_retry(tmp_path):
    now = utcnow()
    delivery = FixtureDelivery()
    delivery.denied = True
    async with Repository(tmp_path / "denied.sqlite3") as repo:
        await repo.update_settings(201, {"channel_id": 301})
        await store(repo, synthetic(now), now)
        notifications = Notifications(repo, delivery)
        await notifications.tick(connected=True, now=now)
        await notifications.tick(connected=True, now=now)
        assert await repo.outbox_counts() == {"failed": 1}
        assert (await repo.list_logs())[0]["level"] == "ERROR"
        await repo.update_settings(201, {"channel_id": 302})
        assert await repo.retry_failed() == 1
        delivery.denied = False
        await notifications.tick(connected=True, now=utcnow())
        assert delivery.sent == ["new"]
        assert (await repo.publication("201", 1))["channel_id"] == "302"
        assert (await repo.stats(guild_id=201))["messages_sent"] == 1


@pytest.mark.parametrize("recorded", [True, False])
async def test_crash_recovery_does_not_send_twice(tmp_path, recorded):
    db_file = tmp_path / "uncertain.sqlite3"
    now = utcnow()
    delivery = FixtureDelivery()
    async with Repository(db_file) as repo:
        settings = await repo.update_settings(201, {"channel_id": 301})
        offer_id = await store(repo, synthetic(now), now)
        await Notifications(repo, delivery).tick(connected=False, now=now)
        event = await repo.claim(now)
        assert event.action == "new"
        if recorded:
            await delivery.publish(event, settings, await repo.get_offer(offer_id))
    async with Repository(db_file) as repo:
        await Notifications(repo, delivery).tick(connected=True, now=now + timedelta(minutes=10))
        assert await repo.outbox_counts() == ({"sent": 1} if recorded else {"review": 1})
        assert len(delivery.sent) == int(recorded)


class FixtureSource:
    min_interval = 300
    platforms = ("epic",)

    def __init__(self, name, result):
        self.name = name
        self.result = result
        self.calls = 0

    async def fetch(self, region, currency):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FixtureRateLimit(Exception):
    retry_after = 900


async def test_rate_limit_failure_isolation_and_existing_offer_preserved(tmp_path):
    now = utcnow()
    good = FixtureSource("official_fixture", [synthetic(now)])
    bad = FixtureSource("rate_limit", FixtureRateLimit("fixture"))
    malformed = FixtureSource("malformed", {"unexpected": True})
    async with Repository(tmp_path / "scanner.sqlite3") as repo:
        existing = await store(repo, synthetic(now, product_id="existing"), now)
        engine = Engine(repo, [good, bad, malformed])

        class ConnectedFixture:
            gateway_connected = True
            commands_synced = True
            guilds = []

            def is_closed(self):
                return False

        engine.discord = ConnectedFixture()
        assert await engine.scan() == {"status": "degraded", "checked": 3, "accepted": 1, "failed": 2}
        status = await engine.status()
        assert status["discord_connected"] and status["state"] == "degraded"
        blocked = next(source for source in status["sources"] if source["name"] == "rate_limit")
        wait = datetime.fromisoformat(blocked["next_check_at"]) - datetime.fromisoformat(blocked["last_checked_at"])
        assert wait.total_seconds() >= 899
        assert (await engine.scan(force=True))["status"] == "cooldown"
        assert good.calls == bad.calls == 1
        assert (await repo.get_offer(existing)).withdrawn_at is None


async def test_concurrent_offer_writes_reminder_and_bound_search(tmp_path):
    now = utcnow()
    async with Repository(tmp_path / "concurrent.sqlite3") as repo:
        item = synthetic(now)
        results = await asyncio.gather(*(store(repo, item, now) for _ in range(10)))
        assert len(set(results)) == 1
        assert not await repo.list_offers(query="' OR 1=1;--", status="all")
        assert await repo.set_reminder("401", results[0], now, "de")
        delivery = FixtureDelivery()
        await Notifications(repo, delivery).tick(connected=True, now=now)
        assert delivery.sent == ["reminder"]
        assert not await repo.set_reminder("401", results[0], now, "de")
        assert (await repo.stats())["savings_minor"] == 1999


async def test_undated_giveaway_stale_without_fabricated_expiry(tmp_path):
    now = utcnow()
    async with Repository(tmp_path / "stale.sqlite3") as repo:
        candidate = synthetic(now, kind=Kind.GIVEAWAY, ends_at=None)
        await store(repo, candidate, now)
        assert len(await repo.list_offers(now=now + timedelta(minutes=29))) == 1
        assert not await repo.list_offers(now=now + timedelta(minutes=31))
        assert not await repo.list_offers(status="history", now=now + timedelta(minutes=31))


async def test_database_backup_restore_and_timezone(tmp_path):
    config = Config(data_dir=tmp_path)
    now = datetime.fromisoformat("2026-03-29T00:30:00+00:00")
    assert now.astimezone(ZoneInfo("Europe/Vienna")).hour == 1
    assert (now + timedelta(hours=1)).astimezone(ZoneInfo("Europe/Vienna")).hour == 3
    async with Repository(config.database) as repo:
        await repo.update_settings(201, {"timezone": "Europe/Vienna"})
        await store(repo, synthetic(now), now)
        snapshot = await repo.backup(config.backups)
        await repo.update_settings(201, {"timezone": "UTC"})
    await asyncio.to_thread(restore, config, snapshot)
    async with Repository(config.database) as repo:
        assert (await repo.get_settings(201)).timezone == "Europe/Vienna"
        assert (await repo.list_offers(status="all"))[0].starts_at.tzinfo is not None
