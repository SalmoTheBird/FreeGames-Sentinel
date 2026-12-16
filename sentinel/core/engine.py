import asyncio
import logging
from datetime import datetime, timedelta
from pathlib import Path

from sentinel.core.notifications import Notifications
from sentinel.core.scanner import Scanner, safe_error
from sentinel.models import stamp, utcnow

LOG = logging.getLogger(__name__)


class Engine:
    def __init__(self, repository, providers, *, region="AT", currency="EUR", timezone="Europe/Vienna",
                 scan_interval=300, backup_dir: Path | None = None):
        self.repo = repository
        self.scanner = Scanner(repository, providers, interval=scan_interval)
        self.notifications = Notifications(repository)
        self.region, self.currency, self.timezone = region, currency, timezone
        self.backup_dir = backup_dir
        self.started_at = utcnow()
        self.next_scan_at = None
        self.discord = None
        self.discord_error = None
        self.heartbeat: dict[str, datetime] = {}
        self.loop_errors: dict[str, str] = {}

    @property
    def connected(self):
        return bool(self.discord and self.discord.gateway_connected and not self.discord.is_closed())

    async def scan(self, *, force=False):
        # Manual requests share provider cooldowns with scheduled work.
        configured = await self.repo.list_settings()
        scopes = sorted({(self.region, self.currency)} | {
            (settings.region, settings.currency) for settings in configured if settings.enabled and settings.channel_id
        })
        return await self.scanner.scan(scopes)

    async def status(self, *, region=None, currency=None):
        now = utcnow()
        region, currency = region or self.region, currency or self.currency
        sources = []
        latest_scan = None
        for provider in self.scanner.providers:
            row = await self.repo.get_source(provider.name, region, currency)
            for name in ("last_checked_at", "last_success_at", "next_check_at"):
                row.setdefault(name, None)
            checked = row["last_checked_at"]
            if checked and (latest_scan is None or datetime.fromisoformat(checked) > latest_scan):
                latest_scan = datetime.fromisoformat(checked)
            if row.get("state") == "ok" and checked and (
                now - datetime.fromisoformat(checked)
            ).total_seconds() > max(provider.min_interval, self.scanner.interval) * 2 + self.scanner.timeout:
                row["state"] = "stale"
            row.setdefault("state", "waiting")
            row.setdefault("count", 0)
            row.setdefault("error", None)
            row.setdefault("elapsed_ms", None)
            sources.append(row | {"name": provider.name, "platforms": list(provider.platforms), "enabled": True})
        from sentinel.providers import PLATFORM_INFO
        sources.extend({"name": info["label"], "platforms": [platform], "enabled": False,
                        "state": "unavailable", "elapsed_ms": None, "count": 0, "last_checked_at": None,
                        "last_success_at": None, "error": None, "next_check_at": None}
                       for platform, info in PLATFORM_INFO.items() if info["status"] == "unavailable")

        outbox = await self.repo.outbox_counts()
        active = [source["state"] for source in sources if source["enabled"]]
        discord_unhealthy = self.discord and (now - self.started_at).total_seconds() > 90 and (
            not self.connected or not self.discord.commands_synced
        )
        if self.loop_errors or outbox.get("review") or outbox.get("failed") or self.discord_error or discord_unhealthy:
            state = "degraded"
        elif active and all(state == "ok" for state in active):
            state = "ok"
        elif active and "waiting" in active and all(state in {"waiting", "ok"} for state in active):
            state = "starting"
        else:
            state = "degraded"
        return {
            "state": state, "started_at": stamp(self.started_at),
            "uptime_seconds": int((now - self.started_at).total_seconds()),
            "next_scan_at": stamp(self.next_scan_at) if self.next_scan_at else None,
            "last_scan_at": stamp(latest_scan) if latest_scan else None,
            "discord_enabled": self.discord is not None, "discord_connected": self.connected,
            "discord_commands_synced": bool(self.discord and self.discord.commands_synced),
            "discord_error": self.discord_error,
            "discord_guilds": [{"id": str(guild.id), "name": guild.name} for guild in self.discord.guilds]
            if self.discord else [],
            "region": region, "currency": currency, "timezone": self.timezone, "sources": sources,
            "outbox": outbox, "watchdog_errors": dict(self.loop_errors),
        }

    async def _repeat(self, name, interval, operation):
        delay = interval
        while True:
            self.heartbeat[name] = utcnow()
            try:
                await operation()
            except Exception as error:
                self.loop_errors[name] = safe_error(error)
                LOG.error("%s · %s", name, self.loop_errors[name])
                try:
                    await self.repo.log("ERROR", name, self.loop_errors[name])
                except Exception:
                    LOG.error("SQLite-Diagnose fehlgeschlagen")
                delay = min(max(interval, delay * 2), max(interval, 300))
            else:
                self.loop_errors.pop(name, None)
                delay = interval
            self.heartbeat[name] = utcnow()
            if name == "Scanner":
                self.next_scan_at = self.heartbeat[name] + timedelta(seconds=delay)
            await asyncio.sleep(delay)

    async def _scheduled_scan(self):
        self.next_scan_at = None
        await self.scan()

    async def _backup(self):
        await self.repo.backup(self.backup_dir)
        await self.repo.maintenance()
        await self.repo.log("INFO", "SQLite", "Sicherung erfolgreich")

    async def _watchdog(self):
        while True:
            await asyncio.sleep(30)
            now = utcnow()
            for name, allowance in (("Scanner", 900), ("Discord-Versand", 900), ("SQLite-Sicherung", 90000)):
                last = self.heartbeat.get(name)
                if last and (now - last).total_seconds() > allowance and name not in self.loop_errors:
                    self.loop_errors[name] = "Hintergrundaufgabe ohne aktuellen Fortschritt"
                    await self.repo.log("ERROR", "Watchdog", f"{name}: {self.loop_errors[name]}")

    def tasks(self):
        tasks = [
            asyncio.create_task(self._repeat("Scanner", self.scanner.interval, self._scheduled_scan), name="scanner"),
            asyncio.create_task(self._repeat("Discord-Versand", 12, lambda: self.notifications.tick(
                connected=self.connected)), name="notifications"),
            asyncio.create_task(self._watchdog(), name="watchdog"),
        ]
        if self.backup_dir:
            tasks.append(asyncio.create_task(self._repeat("SQLite-Sicherung", 86400, self._backup), name="backup"))
        return tasks
