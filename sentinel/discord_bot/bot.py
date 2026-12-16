import asyncio
import logging
from contextlib import suppress

import aiohttp
import discord
from discord import app_commands

from .commands import register_commands
from .delivery import DiscordDelivery
from .offer_views import OfferAction
from .permissions import NO_MENTIONS


log = logging.getLogger(__name__)


class SentinelBot(discord.Client):
    def __init__(self, db, engine, *, command_guild_id: int | None = None):
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(intents=intents, allowed_mentions=NO_MENTIONS, max_messages=None)
        self.db = db
        self.engine = engine
        self.command_guild_id = command_guild_id
        self.tree = app_commands.CommandTree(self)
        self.delivery = DiscordDelivery(self)
        self.blacklist_lock = asyncio.Lock()
        self.gateway_connected = False
        self.commands_synced = False
        self._command_sync_task: asyncio.Task | None = None
        register_commands(self)

    async def setup_hook(self):
        self.add_dynamic_items(OfferAction)
        if self.command_guild_id is not None:
            guild = discord.Object(id=self.command_guild_id)
            self.tree.copy_global_to(guild=guild)

    async def on_ready(self):
        self.gateway_connected = True
        self.engine.discord_error = None
        log.info("Discord gateway ready; servers=%d", len(self.guilds))
        if not self.commands_synced and (
            self._command_sync_task is None or self._command_sync_task.done()
        ):
            self._command_sync_task = asyncio.create_task(self._sync_commands(), name="discord-command-sync")

    async def _sync_commands(self):
        target = discord.Object(id=self.command_guild_id) if self.command_guild_id else None
        delay = 15
        while not self.is_closed():
            try:
                await self.tree.sync(guild=target)
            except (app_commands.CommandSyncFailure, discord.Forbidden) as error:
                log.error("Discord slash command registration rejected (%s)", type(error).__name__)
                return
            except (discord.HTTPException, OSError, aiohttp.ClientError, discord.RateLimited) as error:
                if isinstance(error, discord.HTTPException) and 400 <= error.status < 500 and error.status != 429:
                    log.error("Discord slash command registration rejected (HTTP %d)", error.status)
                    return
                log.warning("Discord slash command registration delayed (%s)", type(error).__name__)
                await asyncio.sleep(max(delay, getattr(error, "retry_after", 0)))
                delay = min(delay * 2, 300)
            else:
                self.commands_synced = True
                log.info("Discord slash commands registered")
                return

    async def on_disconnect(self):
        self.gateway_connected = False
        log.warning("Discord gateway disconnected; reconnecting when possible")

    async def on_resumed(self):
        self.gateway_connected = True
        self.engine.discord_error = None
        log.info("Discord gateway session resumed")

    async def on_error(self, event_method, /, *args, **kwargs):
        log.error("Discord gateway event failed (%s)", event_method)

    async def close(self):
        self.gateway_connected = False
        if self._command_sync_task:
            self._command_sync_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._command_sync_task
        await super().close()
