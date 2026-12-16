import asyncio
import json
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import aiosqlite

from sentinel.models import Candidate, Event, GuildSettings, Kind, Offer, stamp, utcnow


class Repository:
    def __init__(self, path: Path, *, region="AT", currency="EUR", timezone="Europe/Vienna"):
        self.path = Path(path)
        self.defaults = {"region": region, "currency": currency, "timezone": timezone}
        self.lock = asyncio.Lock()
        self.connection: aiosqlite.Connection | None = None

    async def __aenter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = await aiosqlite.connect(self.path, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        try:
            await self.connection.execute("PRAGMA journal_mode=WAL")
            await self.connection.execute("PRAGMA synchronous=FULL")
            await self.connection.execute("PRAGMA busy_timeout=5000")
            await self.connection.execute("PRAGMA foreign_keys=ON")
            migrations = Path(__file__).with_name("migrations")
            version = (await self._rows("PRAGMA user_version"))[0][0]
            files = sorted(migrations.glob("[0-9][0-9][0-9]_*.sql"))
            if not files or version > int(files[-1].name[:3]):
                raise RuntimeError("SQLite-Schemaversion wird nicht unterstützt")
            for file in files:
                number = int(file.name[:3])
                if number > version:
                    await self.connection.executescript(
                        f"BEGIN IMMEDIATE;\n{file.read_text(encoding='utf-8')}\nPRAGMA user_version={number};\nCOMMIT;"
                    )
            # A crash while awaiting Discord leaves the remote outcome unknown.
            await self.connection.execute(
                "UPDATE outbox SET state='pending', uncertain=1 WHERE state='sending'"
            )
        except BaseException:
            await self.connection.close()
            raise
        return self

    async def __aexit__(self, *_):
        await self.connection.close()

    async def _rows(self, sql, args=()):
        async with self.connection.execute(sql, args) as cursor:
            return await cursor.fetchall()

    @asynccontextmanager
    async def _transaction(self):
        async with self.lock:
            try:
                await self.connection.execute("BEGIN IMMEDIATE")
                yield self.connection
                await self.connection.commit()
            except BaseException:
                await self.connection.rollback()
                raise

    def _settings(self, guild_id, row=None):
        return GuildSettings.model_validate_json(row["payload"]) if row else GuildSettings(
            guild_id=str(guild_id), **self.defaults
        )

    async def get_settings(self, guild_id):
        async with self.lock:
            rows = await self._rows("SELECT payload FROM guilds WHERE guild_id=?", (str(guild_id),))
        return self._settings(guild_id, rows[0] if rows else None)

    async def list_settings(self):
        async with self.lock:
            rows = await self._rows("SELECT guild_id,payload FROM guilds ORDER BY guild_id")
        return [self._settings(row["guild_id"], row) for row in rows]

    async def _write_settings(self, conn, settings):
        await conn.execute(
            "INSERT INTO guilds VALUES (?,?) ON CONFLICT(guild_id) DO UPDATE SET payload=excluded.payload",
            (settings.guild_id, settings.model_dump_json()),
        )
        return settings

    async def save_settings(self, settings: GuildSettings):
        settings = GuildSettings.model_validate(settings.model_dump())
        async with self._transaction() as conn:
            return await self._write_settings(conn, settings)

    async def update_settings(self, guild_id, patch):
        guild_id = str(guild_id)
        async with self._transaction() as conn:
            rows = await self._rows("SELECT payload FROM guilds WHERE guild_id=?", (guild_id,))
            previous = self._settings(guild_id, rows[0] if rows else None)
            settings = GuildSettings.model_validate(previous.model_dump() | dict(patch) | {"guild_id": guild_id})
            return await self._write_settings(conn, settings)

    async def upsert_offer(self, candidate: Candidate, confidence, sources, reasons, now):
        if candidate.kind in {Kind.KEEP, Kind.GIVEAWAY, Kind.UPCOMING}:
            kinds = (Kind.KEEP, Kind.GIVEAWAY, Kind.UPCOMING)
        else:
            kinds = (candidate.kind,) * 3
        start = stamp(candidate.starts_at) if candidate.starts_at else None
        end = stamp(candidate.ends_at) if candidate.ends_at else None
        checked = stamp(now)
        async with self._transaction() as conn:
            rows = await self._rows(
                """SELECT * FROM offers WHERE platform=? AND product_id=? AND region=? AND currency=?
                   AND kind IN (?,?,?) ORDER BY id DESC LIMIT 50""",
                (candidate.platform, candidate.product_id, candidate.region, candidate.currency, *kinds),
            )
            row = next((item for item in rows if
                        (start and item["starts_at"] == start) or
                        (not start and not item["starts_at"] and
                         (item["ends_at"] is None or item["ends_at"] >= checked)) or
                        (not item["starts_at"] and end and item["ends_at"] == end) or
                        (not start and end and item["ends_at"] == end)), None)
            await conn.execute(
                """INSERT INTO games VALUES (?,?,?,?) ON CONFLICT(platform,product_id)
                   DO UPDATE SET title=excluded.title,store_url=excluded.store_url""",
                (candidate.platform, candidate.product_id, candidate.title, candidate.url),
            )
            payload = json.dumps(candidate.model_dump(mode="json") | {
                "confidence": confidence, "sources": sources, "reasons": reasons,
            }, ensure_ascii=False)
            if row:
                action = "extended" if end and row["ends_at"] and end > row["ends_at"] else "updated"
                if row["withdrawn_at"] and action != "extended":
                    action = "restored"
                await conn.execute(
                    """UPDATE offers SET kind=?,starts_at=?,ends_at=?,withdrawn_at=NULL,checked_at=?,
                       original_minor=?,title_fold=?,payload=? WHERE id=?""",
                    (candidate.kind, start, end, checked, candidate.original_minor, candidate.title.casefold(),
                     payload, row["id"]),
                )
                offer_id = row["id"]
                changed_window = row["ends_at"] != end or row["starts_at"] != start
                if action == "restored" or changed_window:
                    await conn.execute(
                        "INSERT INTO offer_history(offer_id,created_at,action,previous_end,current_end) VALUES(?,?,?,?,?)",
                        (offer_id, checked, action, row["ends_at"], end),
                    )
            else:
                async with conn.execute(
                    """INSERT INTO offers(platform,product_id,kind,region,currency,starts_at,ends_at,first_seen,
                       checked_at,original_minor,title_fold,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (candidate.platform, candidate.product_id, candidate.kind, candidate.region, candidate.currency,
                     start, end, checked, checked, candidate.original_minor, candidate.title.casefold(), payload),
                ) as cursor:
                    offer_id = cursor.lastrowid
                await conn.execute(
                    "INSERT INTO offer_history(offer_id,created_at,action,current_end) VALUES(?,?,'new',?)",
                    (offer_id, checked, end),
                )
        return offer_id

    async def withdraw(self, candidate, now):
        kinds = (Kind.KEEP, Kind.GIVEAWAY, Kind.UPCOMING) if candidate.kind in (
            Kind.KEEP, Kind.GIVEAWAY, Kind.UPCOMING) else (candidate.kind,) * 3
        current = stamp(now)
        async with self._transaction() as conn:
            rows = await self._rows(
                """SELECT id,ends_at FROM offers WHERE platform=? AND product_id=? AND region=? AND currency=?
                   AND kind IN (?,?,?) AND withdrawn_at IS NULL
                   AND (starts_at IS NULL OR starts_at<=?) AND (ends_at IS NULL OR ends_at>?)""",
                (candidate.platform, candidate.product_id, candidate.region, candidate.currency, *kinds,
                 current, current),
            )
            await conn.executemany("UPDATE offers SET withdrawn_at=? WHERE id=?",
                                   [(current, row["id"]) for row in rows])
            await conn.executemany(
                "INSERT INTO offer_history(offer_id,created_at,action,previous_end) VALUES(?,?,'withdrawn',?)",
                [(row["id"], current, row["ends_at"]) for row in rows],
            )

    @staticmethod
    def _offer(row):
        return Offer.model_validate(json.loads(row["payload"]) | {
            key: row[key] for key in ("id", "first_seen", "checked_at", "withdrawn_at", "starts_at", "ends_at")
        })

    async def get_offer(self, offer_id):
        async with self.lock:
            rows = await self._rows("SELECT * FROM offers WHERE id=?", (offer_id,))
        return self._offer(rows[0]) if rows else None

    async def list_offers(self, *, status="active", platform=None, region="AT", currency="EUR", query=None,
                          kind=None, limit=25, offset=0, now=None):
        now = now or utcnow()
        current = stamp(now)
        clauses = ["region=?", "currency=?"]
        args = [region, currency]
        if status in {"active", "ending"}:
            clauses += ["withdrawn_at IS NULL", "(starts_at IS NULL OR starts_at<=?)",
                        "(ends_at IS NULL OR ends_at>?)", "kind!='upcoming'",
                        "(ends_at IS NOT NULL OR kind!='giveaway' OR checked_at>=?)"]
            args += [current, current, stamp(now - timedelta(minutes=30))]
        if status == "upcoming":
            clauses += ["withdrawn_at IS NULL", "starts_at>?", "(ends_at IS NULL OR ends_at>?)"]
            args += [current, current]
        if status == "ending":
            clauses += ["ends_at<=?"]
            args += [stamp(now + timedelta(hours=24))]
        if status == "history":
            clauses += ["(withdrawn_at IS NOT NULL OR ends_at<=?)"]
            args += [current]
        if platform:
            clauses.append("platform=?")
            args.append(platform)
        if kind:
            clauses.append("kind=?")
            args.append(str(kind))
        if query:
            clauses.append("instr(title_fold,?)>0")
            args.append(query.casefold()[:300])
        order = {
            "ending": "ends_at,id", "upcoming": "starts_at,id",
            "history": "coalesce(withdrawn_at,ends_at) DESC,id DESC",
        }.get(status, "CASE kind WHEN 'free_to_keep' THEN 0 WHEN 'giveaway' THEN 1 ELSE 2 END,id DESC")
        async with self.lock:
            rows = await self._rows(
                f"SELECT * FROM offers WHERE {' AND '.join(clauses)} ORDER BY {order} LIMIT ? OFFSET ?",
                (*args, max(1, min(500, limit)), max(0, offset)),
            )
        return [self._offer(row) for row in rows]

    async def notification_offers(self, settings, now):
        # Already published items remain eligible for lifecycle handling after an outage.
        current = stamp(now)
        horizon = stamp(now - timedelta(hours=6))
        undated_horizon = stamp(now - timedelta(minutes=30))
        async with self.lock:
            rows = await self._rows(
                """SELECT * FROM offers WHERE region=? AND currency=? AND
                   ((checked_at>=? AND withdrawn_at IS NULL AND (ends_at IS NULL OR ends_at>?)
                    AND (ends_at IS NOT NULL OR kind!='giveaway' OR checked_at>=?)) OR
                   id IN (SELECT offer_id FROM outbox WHERE guild_id=? AND action='new' AND state='sent'))
                   ORDER BY CASE kind WHEN 'free_to_keep' THEN 0 ELSE 1 END,id""",
                (settings.region, settings.currency, horizon, current, undated_horizon, settings.guild_id),
            )
        return [self._offer(row) for row in rows]

    async def stats(self, region="AT", currency="EUR", *, timezone=None, guild_id=None):
        now = utcnow()
        current = stamp(now)
        local = now.astimezone(ZoneInfo(timezone or self.defaults["timezone"]))
        day = stamp(local.replace(hour=0, minute=0, second=0, microsecond=0))
        async with self.lock:
            result = dict((await self._rows(
                """SELECT count(*) AS total,
                   coalesce(sum(withdrawn_at IS NULL AND (starts_at IS NULL OR starts_at<=?)
                       AND (ends_at IS NULL OR ends_at>?) AND kind!='upcoming'
                       AND (ends_at IS NOT NULL OR kind!='giveaway' OR checked_at>=?)),0) AS active,
                   coalesce(sum(first_seen>=?),0) AS found_today,
                   coalesce(sum(CASE WHEN kind IN ('free_to_keep','giveaway') AND (starts_at IS NULL OR starts_at<=?)
                       THEN original_minor ELSE 0 END),0) AS savings_minor
                   FROM offers WHERE region=? AND currency=?""",
                (current, current, stamp(now - timedelta(minutes=30)), day, current, region, currency),
            ))[0])
            result.update(dict((await self._rows(
                """SELECT coalesce(sum(ok=1),0) AS scan_success,coalesce(sum(ok=0),0) AS scan_error
                   FROM scans WHERE region=? AND currency=?""", (region, currency),
            ))[0]))
            if guild_id is not None:
                result["messages_sent"] = (await self._rows(
                    """SELECT count(*) FROM outbox WHERE guild_id=? AND state='sent' AND message_id IS NOT NULL""",
                    (str(guild_id),),
                ))[0][0]
            result["per_platform"] = [dict(row) for row in await self._rows(
                "SELECT platform,count(*) AS count FROM offers WHERE region=? AND currency=? GROUP BY platform "
                "ORDER BY count DESC,platform", (region, currency),
            )]
            for key, width, size in (("per_day", 10, 30), ("per_month", 7, 12)):
                rows = await self._rows(
                    f"""SELECT substr(first_seen,1,{width}) AS period,count(*) AS count FROM offers
                        WHERE region=? AND currency=? GROUP BY period ORDER BY period DESC LIMIT ?""",
                    (region, currency, size),
                )
                result[key] = [dict(row) for row in reversed(rows)]
        return result

    async def get_source(self, name, region, currency):
        async with self.lock:
            rows = await self._rows(
                "SELECT payload FROM source_state WHERE name=? AND region=? AND currency=?", (name, region, currency)
            )
        return json.loads(rows[0]["payload"]) if rows else {}

    async def record_source(self, name, region, currency, state, now):
        async with self._transaction() as conn:
            await conn.execute(
                """INSERT INTO source_state VALUES(?,?,?,?) ON CONFLICT(name,region,currency)
                   DO UPDATE SET payload=excluded.payload""", (name, region, currency, json.dumps(state)),
            )
            await conn.execute(
                "INSERT INTO scans(created_at,region,currency,source,ok) VALUES(?,?,?,?,?)",
                (stamp(now), region, currency, name, int(state["state"] == "ok")),
            )

    async def log(self, level, component, message):
        async with self._transaction() as conn:
            await conn.execute("INSERT INTO logs(created_at,level,component,message) VALUES (?,?,?,?)",
                               (stamp(utcnow()), level.upper()[:12], component[:80], message[:1000]))

    async def list_logs(self, level=None, query=None, limit=100, offset=0):
        async with self.lock:
            rows = await self._rows(
                """SELECT * FROM logs WHERE (? IS NULL OR level=?)
                   AND (? IS NULL OR instr(lower(component || ' ' || message),lower(?))>0)
                   ORDER BY id DESC LIMIT ? OFFSET ?""",
                (level, level.upper() if level else None, query, query, max(1, min(500, limit)), max(0, offset)),
            )
        return [dict(row) for row in rows]

    async def set_reminder(self, user_id, offer_id, due_at, locale):
        user = GuildSettings.snowflake(user_id)
        if locale not in {"de", "en"} or not due_at.tzinfo:
            raise ValueError("Ungültige Erinnerung")
        async with self._transaction() as conn:
            await conn.execute("INSERT INTO users VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET locale=excluded.locale",
                               (user, locale))
            async with conn.execute(
                """INSERT INTO reminders(user_id,offer_id,due_at) VALUES(?,?,?)
                   ON CONFLICT(user_id,offer_id) DO UPDATE SET due_at=excluded.due_at, queued=0
                   WHERE reminders.queued=0""", (user, offer_id, stamp(due_at)),
            ) as cursor:
                return cursor.rowcount > 0

    async def queue_reminders(self, now):
        current = stamp(now)
        async with self._transaction() as conn:
            await conn.execute(
                """INSERT OR IGNORE INTO outbox(event_key,action,user_id,offer_id,locale,created_at,due_at)
                   SELECT 'reminder:' || r.user_id || ':' || r.offer_id,'reminder',r.user_id,r.offer_id,
                   u.locale,?,? FROM reminders r JOIN users u USING(user_id) WHERE r.queued=0 AND r.due_at<=?""",
                (current, current, current),
            )
            await conn.execute("UPDATE reminders SET queued=1 WHERE due_at<=?", (current,))

    async def enqueue(self, key, action, settings, offer_id, now):
        current = stamp(now)
        async with self._transaction() as conn:
            await conn.execute(
                """INSERT OR IGNORE INTO outbox(event_key,action,guild_id,offer_id,locale,channel_id,created_at,due_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (key, action, settings.guild_id, offer_id, settings.language, settings.channel_id, current, current),
            )

    async def publication(self, guild_id, offer_id):
        async with self.lock:
            rows = await self._rows(
                """SELECT channel_id,message_id,created_at FROM outbox
                   WHERE guild_id=? AND offer_id=? AND action='new' AND state='sent'""", (guild_id, offer_id),
            )
        return dict(rows[0]) if rows else None

    async def extensions(self, offer_id, since):
        async with self.lock:
            return await self._rows(
                """SELECT id,current_end FROM offer_history WHERE offer_id=? AND created_at>=? AND action='extended'
                   ORDER BY id DESC LIMIT 1""", (offer_id, since),
            )

    async def claim(self, now):
        current = stamp(now)
        async with self._transaction() as conn:
            rows = await self._rows(
                """SELECT id,action,guild_id,user_id,offer_id,locale,channel_id,created_at,attempts,uncertain,in_flight_at
                   FROM outbox WHERE state='pending' AND due_at<=? ORDER BY id LIMIT 1""", (current,),
            )
            if not rows:
                return None
            row = dict(rows[0])
            row["attempts"] += 1
            if row["guild_id"] and not row["uncertain"] and row["action"] != "expired":
                configured = await self._rows("SELECT payload FROM guilds WHERE guild_id=?", (row["guild_id"],))
                row["channel_id"] = self._settings(row["guild_id"], configured[0] if configured else None).channel_id
            # Keep the first ambiguous send's time across retries. A clean failure resets the window.
            row["in_flight_at"] = row["in_flight_at"] if row["uncertain"] else current
            await conn.execute("UPDATE outbox SET state='sending',attempts=?,in_flight_at=?,channel_id=? WHERE id=?",
                               (row["attempts"], row["in_flight_at"], row["channel_id"], row["id"]))
            return Event.model_validate(row)

    async def finish(self, event, state, *, message_id=None, channel_id=None, error=None, due_at=None, uncertain=False):
        async with self._transaction() as conn:
            await conn.execute(
                """UPDATE outbox SET state=?, message_id=?,channel_id=coalesce(?,channel_id),error=?,
                   due_at=coalesce(?,due_at),uncertain=? WHERE id=? AND state='sending'""",
                (state, message_id, channel_id, error, stamp(due_at) if due_at else None, int(uncertain), event.id),
            )

    async def outbox_counts(self):
        async with self.lock:
            return {row[0]: row[1] for row in await self._rows("SELECT state,count(*) FROM outbox GROUP BY state")}

    async def cancel(self, event):
        async with self._transaction() as conn:
            await conn.execute("DELETE FROM outbox WHERE id=? AND state='sending' AND uncertain=0", (event.id,))

    async def retry_failed(self):
        async with self._transaction() as conn:
            async with conn.execute(
                """UPDATE outbox SET state='pending',attempts=0,uncertain=0,in_flight_at=NULL,due_at=?
                   WHERE state='failed' AND uncertain=0""", (stamp(utcnow()),)
            ) as cursor:
                return cursor.rowcount

    async def backup(self, directory: Path, *, keep=14):
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"sentinel-{utcnow():%Y%m%dT%H%M%S%f}Z.sqlite3"
        temporary = target.with_suffix(".temporary")
        try:
            async with self.lock, aiosqlite.connect(temporary) as destination:
                await self.connection.backup(destination)
                async with destination.execute("PRAGMA quick_check") as cursor:
                    if (await cursor.fetchone())[0] != "ok":
                        raise RuntimeError("SQLite-Sicherung unvollständig")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        for old in sorted(directory.glob("sentinel-*.sqlite3"), reverse=True)[keep:]:
            old.unlink()
        return target

    async def maintenance(self):
        keep = stamp(utcnow() - timedelta(days=30))
        async with self._transaction() as conn:
            await conn.execute("DELETE FROM logs WHERE created_at<?", (keep,))
