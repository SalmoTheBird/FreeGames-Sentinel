import asyncio
import logging
import re
from datetime import datetime, timedelta
from time import perf_counter

from sentinel.core.verification import verify
from sentinel.models import Candidate, stamp, utcnow

LOG = logging.getLogger(__name__)


def safe_error(error: Exception) -> str:
    # Keep only useful bounded diagnostics and omit query strings or token-shaped fragments.
    message = re.sub(r"https?://\S+", "[URL]", str(error))
    message = re.sub(r"[A-Za-z0-9_./+=-]{32,}", "[redacted]", message)
    return f"{type(error).__name__}: {' '.join(message.split())[:220]}"


class Scanner:
    def __init__(self, repository, providers, *, interval=300, timeout=100, concurrency=4):
        self.repo = repository
        self.providers = providers
        self.interval = interval
        self.timeout = timeout
        self.workers = asyncio.Semaphore(concurrency)
        self.lock = asyncio.Lock()
        self.cache = {}
        self.last_scan_at = None

    async def _fetch(self, provider, region, currency, now, states):
        key = (provider.name, region, currency)
        state = states[provider.name]
        due = state.get("next_check_at")
        if due and datetime.fromisoformat(due) > now:
            return None
        interval = max(self.interval, provider.min_interval)
        async with self.workers:
            start = perf_counter()
            try:
                async with asyncio.timeout(self.timeout):
                    found = await provider.fetch(region, currency)
                if not isinstance(found, list) or not all(isinstance(item, Candidate) for item in found):
                    raise ValueError("Ungültiges Ergebnis aus Provider")
            except Exception as error:
                failed = int(state.get("failures", 0)) + 1
                retry_after = getattr(error, "retry_after", None) or 0
                delay = max(min(21600, interval * (2 ** min(failed - 1, 6))), retry_after)
                state.update(state="circuit_open" if failed >= 3 else "error", failures=failed,
                             error=safe_error(error), next_check_at=stamp(utcnow() + timedelta(seconds=delay)))
                found = None
            else:
                finished = utcnow()
                state.update(state="ok", last_success_at=stamp(finished), failures=0, error=None, count=len(found),
                             next_check_at=stamp(finished + timedelta(seconds=interval)))
                self.cache[key] = (finished, found)
            checked = utcnow()
            state.update(last_checked_at=stamp(checked), elapsed_ms=round((perf_counter() - start) * 1000))
            await self.repo.record_source(provider.name, region, currency, state, checked)
            if found is None:
                LOG.warning("%s %s/%s %s", provider.name, region, currency, state["error"])
                await self.repo.log("WARNING", provider.name, f"{region}/{currency} · {state['error']}")
                return False
            return True

    async def _scan_scope(self, region, currency, now):
        states = {provider.name: await self.repo.get_source(provider.name, region, currency)
                  for provider in self.providers}
        results = await asyncio.gather(*(self._fetch(provider, region, currency, now, states)
                                         for provider in self.providers))
        if not any(result is True for result in results):
            return sum(result is not None for result in results), 0, results.count(False)
        candidates = []
        latest_sources = {provider.name for provider, result in zip(self.providers, results) if result is True}
        current = utcnow()
        for provider in self.providers:
            cached = self.cache.get((provider.name, region, currency))
            if cached and current - cached[0] <= timedelta(seconds=max(self.interval, provider.min_interval) * 2):
                candidates.extend(cached[1])
        accepted, vetoes = verify(candidates, region, currency, current)
        persisted = 0
        for candidate, score, sources, reasons in accepted:
            if candidate.source in latest_sources:
                await self.repo.upsert_offer(candidate, score, sources, reasons, current)
                persisted += 1
        for candidate in vetoes:
            if candidate.source in latest_sources and (not candidate.starts_at or candidate.starts_at <= current):
                await self.repo.withdraw(candidate, current)
        return sum(result is not None for result in results), persisted, results.count(False)

    async def scan(self, scopes):
        if self.lock.locked():
            return {"status": "busy", "checked": 0, "accepted": 0, "failed": 0}
        async with self.lock:
            now = utcnow()
            # Keep cached observations only for installations' currently configured markets.
            self.cache = {key: value for key, value in self.cache.items() if key[1:] in scopes}
            totals = [0, 0, 0]
            for region, currency in scopes:
                result = await self._scan_scope(region, currency, now)
                totals = [left + right for left, right in zip(totals, result)]
            checked, accepted, failed = totals
            if checked:
                self.last_scan_at = utcnow()
                await self.repo.log("INFO" if not failed else "WARNING", "Scanner",
                                    f"{checked} Quellenabfragen, {accepted} bestätigte Beobachtungen, {failed} Fehler")
            return {"status": "degraded" if failed else "ok" if checked else "cooldown",
                    "checked": checked, "accepted": accepted, "failed": failed}
