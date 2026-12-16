import argparse
import asyncio
import contextlib
import getpass
import logging
import os
import re
import signal
import socket
import sqlite3
import sys
import uuid
import warnings
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import aiohttp
import uvicorn

from sentinel import __version__
from sentinel.config import load_config, store_token
from sentinel.core.engine import Engine
from sentinel.core.scanner import safe_error
from sentinel.database import Repository
from sentinel.models import stamp, utcnow
from sentinel.process import InstanceLock, read_json, write_json

LOG = logging.getLogger("sentinel")
PERMISSIONS = 84992


def database(config):
    return Repository(config.database, region=config.region, currency=config.currency, timezone=config.timezone)


async def validate_discord(token):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
        async with session.get("https://discord.com/api/v10/oauth2/applications/@me",
                               headers={"Authorization": f"Bot {token}"}, allow_redirects=False) as response:
            if response.status != 200:
                raise RuntimeError(f"Discord hat die Tokenprüfung abgelehnt (HTTP {response.status})")
            data = await response.json()
    application_id = str(data.get("id", ""))
    if not application_id.isascii() or not application_id.isdecimal():
        raise RuntimeError("Keine App-ID von Discord erhalten")
    return application_id


async def setup():
    print("Discord Developer Portal → Anwendung → Bot → Reset Token")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            token = getpass.getpass("Discord-Bot-Token (Eingabe bleibt verborgen): ").strip()
    except getpass.GetPassWarning as error:
        raise RuntimeError("Setup benötigt ein Terminal mit verdeckter Eingabe") from error
    if not re.fullmatch(r"[A-Za-z0-9._-]{30,200}", token):
        raise RuntimeError("Das Eingabeformat entspricht keinem Discord-Bot-Token")
    load_config(ignore_token=True)
    application_id = await validate_discord(token)
    store_token(token)
    query = urlencode({"client_id": application_id, "scope": "bot applications.commands",
                       "permissions": PERMISSIONS, "integration_type": 0})
    print(f"Discord-Einladung: https://discord.com/oauth2/authorize?{query}")
    print("Start.bat öffnen und /setup im Discord-Server ausführen.")


class DashboardServer(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):
        # The process owns the signals so Discord and SQLite shut down together with Uvicorn.
        yield


async def run_discord(bot, token, engine, stopping):
    delay = 5
    while not stopping.is_set():
        try:
            await bot.start(token, reconnect=True)
            if stopping.is_set():
                return
            raise RuntimeError("Discord-Verbindung wurde beendet")
        except Exception as error:
            import discord

            if isinstance(error, discord.LoginFailure):
                engine.discord_error = "Discord hat den Bot-Token abgelehnt"
                await engine.repo.log("ERROR", "Discord", engine.discord_error)
                return
            engine.discord_error = safe_error(error)
            await engine.repo.log("WARNING", "Discord", engine.discord_error)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)
            await bot.close()
            bot.clear()


async def serve(config):
    from sentinel.providers import build_providers

    identity = uuid.uuid4().hex
    runtime = config.data_dir / "runtime.json"
    stop_file = config.data_dir / "stop.json"
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    previous_handlers = {}
    for sig in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[sig] = signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stopping.set))

    async def control(engine):
        next_status = 0.0
        while not stopping.is_set():
            if read_json(stop_file).get("instance") == identity:
                stopping.set()
                return
            if loop.time() >= next_status:
                status = await engine.status()
                try:
                    write_json(runtime, {"instance": identity, "pid": os.getpid(),
                                         "dashboard": config.dashboard_url if config.dashboard_enabled else None,
                                         "checked_at": stamp(utcnow()), **{
                                             name: status[name] for name in (
                                                 "state", "discord_enabled", "discord_connected", "discord_commands_synced"
                                             )
                                         }})
                except OSError:
                    LOG.warning("Lokale Statusdatei konnte nicht aktualisiert werden")
                next_status = loop.time() + 5
            await asyncio.sleep(0.5)

    try:
        async with database(config) as repo, aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=16), trust_env=False
        ) as session:
            engine = Engine(repo, build_providers(session), region=config.region, currency=config.currency,
                            timezone=config.timezone, scan_interval=config.scan_interval, backup_dir=config.backups)
            server = None
            listener = None
            write_json(runtime, {"instance": identity, "pid": os.getpid(), "dashboard": config.dashboard_url
                                 if config.dashboard_enabled else None, "discord_enabled": config.token is not None})
            tasks = engine.tasks()
            tasks.append(asyncio.create_task(control(engine), name="control"))
            if config.token:
                from sentinel.discord_bot import DiscordDelivery, SentinelBot

                engine.discord = SentinelBot(repo, engine, command_guild_id=config.command_guild_id)
                engine.notifications.delivery = DiscordDelivery(engine.discord)
                tasks.append(asyncio.create_task(run_discord(
                    engine.discord, config.token.get_secret_value(), engine, stopping), name="discord"))
            else:
                LOG.info("Discord ist deaktiviert. Scanner und optionales Dashboard laufen separat.")
            if config.dashboard_enabled:
                from sentinel.dashboard import create_app

                app = create_app(repo, engine, dashboard_token=(config.dashboard_token.get_secret_value()
                                 if config.dashboard_token else None), public_url=config.dashboard_public_url)
                server = DashboardServer(uvicorn.Config(
                    app, host=config.dashboard_host, port=config.dashboard_port, access_log=False,
                    proxy_headers=bool(config.dashboard_public_url), forwarded_allow_ips="127.0.0.1,::1",
                    timeout_graceful_shutdown=5,
                ))
                listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                try:
                    listener.bind((config.dashboard_host, config.dashboard_port))
                except OSError as error:
                    listener.close()
                    LOG.error("Dashboard-Port %s nicht verfügbar (%s)", config.dashboard_port, type(error).__name__)
                    engine.loop_errors["Dashboard"] = "Dashboard-Port konnte nicht geöffnet werden"
                    server = None
                    config.dashboard_enabled = False
                else:
                    tasks.append(asyncio.create_task(server.serve(sockets=[listener]), name="dashboard"))
            LOG.info("FreeGames Sentinel %s · %s/%s · Datenbank %s", __version__, config.region, config.currency,
                     config.database)
            try:
                while not stopping.is_set():
                    for task in tasks:
                        if task.done() and task.get_name() not in {"control", "discord"}:
                            error = task.exception()
                            raise RuntimeError(f"Hintergrundaufgabe beendet: {task.get_name()}") from error
                        if task.done() and task.get_name() == "discord" and task.exception():
                            raise RuntimeError("Discord-Hintergrundaufgabe fehlgeschlagen") from task.exception()
                    try:
                        await asyncio.wait_for(stopping.wait(), 1)
                    except TimeoutError:
                        pass
            finally:
                stopping.set()
                if server:
                    server.should_exit = True
                    dashboard = next(task for task in tasks if task.get_name() == "dashboard")
                    try:
                        async with asyncio.timeout(7):
                            await asyncio.shield(dashboard)
                    except (TimeoutError, SystemExit):
                        pass
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                if engine.discord:
                    await engine.discord.close()
                if listener:
                    listener.close()
    finally:
        runtime.unlink(missing_ok=True)
        if read_json(stop_file).get("instance") == identity:
            stop_file.unlink(missing_ok=True)
        for sig, previous in previous_handlers.items():
            signal.signal(sig, previous)


async def db_command(config, args):
    from sentinel.providers import build_providers

    async with database(config) as repo:
        if args.command == "init":
            print(f"SQLite bereit: {config.database}")
        elif args.command == "backup":
            print(await repo.backup(config.backups))
        elif args.command == "retry-failed":
            print(f"Fehlgeschlagene, sicher erneut versendbare Vorgänge eingereiht: {await repo.retry_failed()}")
        else:
            async with aiohttp.ClientSession() as session:
                engine = Engine(repo, build_providers(session), region=config.region, currency=config.currency,
                                timezone=config.timezone, scan_interval=config.scan_interval)
                result = await engine.scan()
                print(result)
                for source in (await engine.status())["sources"]:
                    if source["enabled"]:
                        print(source["name"], source["state"], source["count"], source["error"] or "")
                return 1 if result["failed"] and not result["accepted"] else 0
    return 0


def restore(config, source: Path):
    source = source.resolve(strict=True)
    if source == config.database or (config.database.exists() and source.samefile(config.database)):
        raise RuntimeError("Quelle und Zieldatenbank müssen verschieden sein")
    with contextlib.closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as snapshot:
        if snapshot.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("Sicherungsdatei hat die SQLite-Integritätsprüfung nicht bestanden")
        if snapshot.execute("PRAGMA user_version").fetchone()[0] != 1 or not snapshot.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='outbox'"
        ).fetchone():
            raise RuntimeError("Die Datei ist keine unterstützte FreeGames-Sentinel-Sicherung")
        if config.database.exists():
            async def safety():
                async with database(config) as repo:
                    print(f"Sicherung vor Wiederherstellung: {await repo.backup(config.backups)}")
            asyncio.run(safety())
        with contextlib.closing(sqlite3.connect(config.database)) as destination:
            snapshot.backup(destination)
        print(f"Wiederhergestellt: {config.database}")


def main():
    parser = argparse.ArgumentParser(prog="FreeGames Sentinel")
    parser.add_argument("--version", action="version", version=__version__)
    subs = parser.add_subparsers(dest="command")
    start = subs.add_parser("run")
    start.add_argument("--no-discord", action="store_true")
    start.add_argument("--no-dashboard", action="store_true")
    subs.add_parser("status").add_argument("--health", action="store_true")
    for name in ("setup", "stop", "dashboard", "init", "backup", "scan", "retry-failed"):
        subs.add_parser(name)
    recovery = subs.add_parser("restore")
    recovery.add_argument("file", type=Path)
    args = parser.parse_args()
    command = args.command or "run"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s · %(message)s")
    try:
        if command == "setup":
            asyncio.run(setup())
            return 0
        config = load_config(ignore_token=command != "run" or getattr(args, "no_discord", False))
        lock_path = config.data_dir / "instance.lock"
        if command in {"status", "stop"}:
            try:
                with InstanceLock(lock_path):
                    print("FreeGames Sentinel läuft nicht.")
                    return 1 if command == "status" else 0
            except RuntimeError:
                running = read_json(config.data_dir / "runtime.json")
            if command == "status":
                print(f"FreeGames Sentinel läuft · PID {running.get('pid', '–')} · Zustand {running.get('state', 'startet')}")
                print(f"Discord verbunden: {'ja' if running.get('discord_connected') else 'nein'} · "
                      f"Dashboard {running.get('dashboard') or 'aus'}")
                if args.health:
                    checked = running.get("checked_at")
                    if (running.get("state") != "ok" or not checked
                            or utcnow() - datetime.fromisoformat(checked) > timedelta(seconds=20)):
                        return 1
                return 0
            if not running.get("instance"):
                raise RuntimeError("Instanz startet. Stop in wenigen Sekunden erneut ausführen.")
            write_json(config.data_dir / "stop.json", {"instance": running["instance"]})
            print("Kontrolliertes Beenden angefordert.")
            import time

            for _ in range(80):
                try:
                    with InstanceLock(lock_path):
                        print("FreeGames Sentinel wurde beendet.")
                        return 0
                except RuntimeError:
                    time.sleep(0.25)
            raise RuntimeError("Die Instanz beendet sich noch.")
        if command == "dashboard":
            webbrowser.open(config.dashboard_url)
            return 0
        with InstanceLock(lock_path):
            if command == "run":
                if getattr(args, "no_dashboard", False):
                    config.dashboard_enabled = False
                asyncio.run(serve(config))
            elif command == "restore":
                restore(config, args.file)
            else:
                return asyncio.run(db_command(config, args))
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        print(f"FreeGames Sentinel · {safe_error(error)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
