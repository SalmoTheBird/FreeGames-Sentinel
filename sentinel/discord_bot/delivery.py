import asyncio
import math
from datetime import timedelta

import aiohttp
import discord

from sentinel.models import DeliveryError, GuildSettings, Offer, utcnow

from .embeds import event_nonce, marker, offer_embed, test_embed
from .offer_views import offer_view
from .permissions import NO_MENTIONS, channel_permissions, role_mentions
from .text import ACTIONS, clean, https_url, platform_name, tr


def delivery_error(error: Exception, *, sending: bool = True) -> DeliveryError:
    if isinstance(error, discord.RateLimited):
        return DeliveryError("Discord rate limit", retry_after=math.ceil(error.retry_after))
    if isinstance(error, discord.Forbidden):
        return DeliveryError("Discord denied access (403)", retryable=False)
    if isinstance(error, discord.NotFound):
        return DeliveryError("Discord target no longer exists (404)", retryable=False)
    if isinstance(error, discord.HTTPException):
        if error.status == 429:
            return DeliveryError("Discord rate limit", retry_after=60)
        if error.status < 500:
            return DeliveryError(f"Discord rejected the request ({error.status})", retryable=False)
        return DeliveryError(f"Discord service error ({error.status})", uncertain=sending)
    return DeliveryError("Discord connection interrupted", uncertain=sending)


API_ERRORS = (discord.HTTPException, discord.RateLimited, aiohttp.ClientError, OSError, asyncio.TimeoutError)


class DiscordDelivery:
    def __init__(self, bot: discord.Client):
        self.bot = bot

    async def channel(self, guild_id: str, channel_id: str) -> discord.TextChannel:
        if not self.bot.gateway_connected:
            raise DeliveryError("Discord gateway is not connected")
        try:
            channel = self.bot.get_channel(int(channel_id)) or await self.bot.fetch_channel(int(channel_id))
        except API_ERRORS as error:
            raise delivery_error(error, sending=False) from error
        if not isinstance(channel, discord.TextChannel) or str(channel.guild.id) != guild_id:
            raise DeliveryError("Configured text channel does not belong to this server", retryable=False)
        if missing := channel_permissions(channel):
            raise DeliveryError(f"Missing Discord permissions: {', '.join(missing)}", retryable=False)
        return channel

    async def _target(self, event, settings: GuildSettings) -> discord.TextChannel:
        channel_id = event.channel_id or settings.channel_id
        if not channel_id:
            raise DeliveryError("Discord channel is missing", retryable=False)
        return await self.channel(settings.guild_id, channel_id)

    async def _dm(self, user_id: str) -> discord.DMChannel:
        if not self.bot.gateway_connected:
            raise DeliveryError("Discord gateway is not connected")
        try:
            user = self.bot.get_user(int(user_id)) or await self.bot.fetch_user(int(user_id))
            return user.dm_channel or await user.create_dm()
        except API_ERRORS as error:
            raise delivery_error(error, sending=False) from error

    async def _send(self, channel, **kwargs) -> tuple[str, str]:
        try:
            message = await channel.send(**kwargs)
        except API_ERRORS as error:
            raise delivery_error(error) from error
        return str(message.id), str(channel.id)

    async def publish(self, event, settings: GuildSettings, offer: Offer) -> tuple[str, str]:
        channel = await self._target(event, settings)
        role = channel.guild.get_role(int(settings.role_id)) if settings.role_id else None
        allowed = role_mentions(role)
        content = role.mention if allowed.roles else None
        return await self._send(
            channel,
            content=content,
            embed=offer_embed(offer, settings, action=event.action, event_id=event.id),
            view=offer_view(offer, settings, action=event.action),
            allowed_mentions=allowed,
            nonce=event_nonce(event.id),
        )

    async def edit_expired(self, event, settings: GuildSettings, offer: Offer, publication) -> None:
        await self._edit_publication(event, settings, offer, publication, action="expired")

    async def reopen(self, event, settings: GuildSettings, offer: Offer, publication) -> None:
        await self._edit_publication(event, settings, offer, publication, action="extended")

    async def _edit_publication(self, event, settings, offer, publication, *, action: str) -> None:
        try:
            channel = await self.channel(settings.guild_id, publication["channel_id"])
            message = channel.get_partial_message(int(publication["message_id"]))
            await message.edit(
                content=None,
                embed=offer_embed(offer, settings, action=action),
                view=offer_view(offer, settings, action=action),
                allowed_mentions=NO_MENTIONS,
            )
        except API_ERRORS as error:
            raise delivery_error(error, sending=False) from error

    async def remind(self, event, offer: Offer) -> None:
        if not event.user_id:
            raise DeliveryError("Discord user is missing", retryable=False)
        channel = await self._dm(event.user_id)
        settings = GuildSettings(guild_id=event.user_id, language=event.locale, reminders=False)
        await self._send(
            channel,
            embed=offer_embed(offer, settings, action="reminder", event_id=event.id),
            view=offer_view(offer, settings, action="reminder"),
            allowed_mentions=NO_MENTIONS,
            nonce=event_nonce(event.id),
        )

    async def weekly(self, event, settings: GuildSettings, offers: list[Offer]) -> tuple[str, str]:
        channel = await self._target(event, settings)
        entries = []
        for offer in offers[:12]:
            title = clean(offer.title, 115)
            url = https_url(offer.url)
            formatted = f"[{title}]({url})" if url else title
            entry = f"• {formatted} · {platform_name(offer.platform)}"
            if sum(len(item) + 1 for item in entries) + len(entry) > 3700:
                break
            entries.append(entry)
        if len(offers) > len(entries):
            entries.append(tr(settings.language, "Weitere Angebote unter /free.", "More offers with /free."))
        description = "\n".join(entries) or tr(
            settings.language, "Keine Angebote in diesem Zeitraum.", "No offers in this period."
        )
        embed = discord.Embed(
            title=tr(settings.language, *ACTIONS["weekly"]), description=description,
            timestamp=utcnow(), color=0x517CEF,
        )
        embed.set_footer(text=marker(event.id))
        return await self._send(
            channel, embed=embed, nonce=event_nonce(event.id), allowed_mentions=NO_MENTIONS,
        )

    async def recover(self, event, settings: GuildSettings | None, offer: Offer | None) -> tuple[str, str] | None:
        if event.action == "reminder" and event.user_id:
            channel = await self._dm(event.user_id)
        elif settings:
            channel = await self._target(event, settings)
        else:
            return None
        bot_user = self.bot.user
        if bot_user is None:
            raise DeliveryError("Discord bot user unavailable")
        match = marker(event.id)
        try:
            async for message in channel.history(
                limit=200, after=event.created_at - timedelta(seconds=15), oldest_first=False,
            ):
                if message.author.id != bot_user.id:
                    continue
                for embed in message.embeds:
                    if (embed.footer.text or "").split(" · ")[-1] == match:
                        return str(message.id), str(channel.id)
        except API_ERRORS as error:
            raise delivery_error(error, sending=False) from error
        return None

    async def test(self, settings: GuildSettings) -> None:
        if not settings.channel_id:
            raise DeliveryError("Notification channel is missing", retryable=False)
        channel = await self.channel(settings.guild_id, settings.channel_id)
        await self._send(channel, embed=test_embed(settings.language), allowed_mentions=NO_MENTIONS)
