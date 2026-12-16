import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from sentinel.discord_bot import BOT_PERMISSIONS, DiscordDelivery, SentinelBot
from sentinel.discord_bot.delivery import delivery_error
from sentinel.discord_bot.embeds import event_nonce, marker, offer_embed
from sentinel.discord_bot.offer_views import OfferAction, offer_view, reminder_choices
from sentinel.discord_bot.permissions import has_manage_guild, role_mentions
from sentinel.discord_bot.settings_views import SECTIONS, SettingsView
from sentinel.models import DeliveryError, Event, GuildSettings, Kind, Offer, utcnow


@pytest.fixture
def offer():
    # Synthetic local test data. These fixtures never enter the provider scan or outbox.
    now = utcnow()
    return Offer(
        id=123,
        platform="steam",
        product_id="fixture-123",
        title="Synthetic @everyone Test Game",
        kind=Kind.KEEP,
        source="unit-test",
        url="https://store.steampowered.com/app/123/",
        image_url="https://example.test/cover.png",
        region="AT",
        currency="EUR",
        current_minor=0,
        original_minor=5999,
        starts_at=now - timedelta(hours=1),
        ends_at=now + timedelta(hours=25),
        confidence=96,
        checked_at=now,
        first_seen=now,
        genre="Strategie",
        os=["Windows", "Linux"],
        sources=["unit-test"],
        reasons=["synthetic"],
    )


def test_command_schema_and_permissions():
    bot = SentinelBot(None, None)
    general = {"free", "steam", "epic", "gog", "upcoming", "ending", "search", "history", "stats", "help", "about"}
    admin = {"setup", "settings", "setchannel", "setrole", "platforms", "filters", "language", "test",
             "scan", "status", "diagnostics", "blacklist"}
    assert {command.name for command in bot.tree.get_commands()} == general | admin
    for name in admin:
        command = bot.tree.get_command(name)
        assert command.guild_only and command.default_permissions.manage_guild
        if name != "blacklist":
            assert has_manage_guild in command.checks
    commands = bot.tree.get_command("blacklist").commands
    assert {command.name for command in commands} == {"add", "remove", "list"}
    assert all(has_manage_guild in command.checks for command in commands)
    assert BOT_PERMISSIONS.value == 84992
    assert not BOT_PERMISSIONS.administrator
    assert not bot.intents.message_content
    assert not has_manage_guild(SimpleNamespace(guild_id=1, permissions=discord.Permissions.none()))
    assert not has_manage_guild(SimpleNamespace(guild_id=None, permissions=discord.Permissions.all()))


@pytest.mark.asyncio
async def test_slow_command_is_acknowledged_before_waiting():
    entered_scan = asyncio.Event()
    finish_scan = asyncio.Event()
    response = SimpleNamespace(defer=AsyncMock())
    settings = GuildSettings(guild_id="123")

    async def slow_scan(*, force):
        response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
        assert force
        entered_scan.set()
        await finish_scan.wait()
        return {"status": "ok", "checked": 3, "accepted": 1, "failed": 0}

    bot = SentinelBot(
        SimpleNamespace(get_settings=AsyncMock(return_value=settings)),
        SimpleNamespace(scan=slow_scan),
    )
    interaction = SimpleNamespace(
        response=response, guild_id=123, edit_original_response=AsyncMock(),
    )
    task = asyncio.create_task(bot.tree.get_command("scan").callback(interaction))
    await asyncio.wait_for(entered_scan.wait(), timeout=1)
    assert not task.done()
    finish_scan.set()
    await task
    interaction.edit_original_response.assert_awaited_once()


@pytest.mark.asyncio
async def test_gateway_disconnect_and_resume_change_health():
    engine = SimpleNamespace(discord_error="transient connection failure")
    bot = SentinelBot(None, engine)
    bot.commands_synced = True
    await bot.on_ready()
    assert bot.gateway_connected
    assert engine.discord_error is None
    await bot.on_disconnect()
    assert not bot.gateway_connected
    await bot.on_resumed()
    assert bot.gateway_connected
    await bot.close()
    assert not bot.gateway_connected


@pytest.mark.asyncio
async def test_persistent_buttons_and_expired_embed(offer):
    settings = GuildSettings(guild_id="123")
    embed = offer_embed(offer, settings, event_id=19)
    assert "59,99 €" in embed.fields[0].value
    assert "0,00 €" in embed.fields[0].value
    assert "<t:" in embed.fields[1].value
    assert embed.footer.text.endswith(marker(19))
    assert "@everyone" not in embed.title
    view = offer_view(offer, settings)
    assert view.is_persistent()
    assert len(view.children) == 4
    assert sum(button.url == offer.url for button in view.children if isinstance(button, discord.ui.Button)) == 2
    detail = next(child for child in view.children if isinstance(child, OfferAction) and child.action == "info")
    reconstructed = await OfferAction.from_custom_id(None, detail.item, OfferAction.__discord_ui_compiled_template__.match(detail.custom_id))
    assert reconstructed.offer_id == offer.id

    expired = offer.model_copy(update={"withdrawn_at": utcnow()})
    assert "Abgelaufen" in offer_embed(expired, settings).description
    assert not reminder_choices(expired, "de")
    assert len(offer_view(expired, settings).children) == 2


def test_setup_steps_have_interactive_controls():
    settings = GuildSettings(guild_id="123")
    bot = SentinelBot(None, None)
    for section, _, _ in SECTIONS:
        view = SettingsView(bot, settings, 456, ["epic", "gog", "steam"], setup=True, section=section)
        assert view.children
        assert view.to_components()
        assert view.embed().title.endswith("FreeGames Sentinel")
    platforms = SettingsView(bot, settings, 456, ["epic"], section="platforms")
    select = next(child for child in platforms.children if isinstance(child, discord.ui.Select))
    assert [option.value for option in select.options] == ["epic"]


def test_mentions_are_scoped_to_one_explicitly_configured_role():
    role = SimpleNamespace(id=32, is_default=lambda: False, mentionable=True)
    value = role_mentions(role).to_dict()
    assert value["roles"] == [32]
    assert value["parse"] == []
    default_role = SimpleNamespace(id=1, is_default=lambda: True, mentionable=True)
    assert role_mentions(default_role).to_dict()["parse"] == []
    assert "roles" not in role_mentions(default_role).to_dict()


def test_discord_rate_limit_remains_retryable():
    throttled = delivery_error(discord.RateLimited(1.2))
    assert throttled.retryable and throttled.retry_after == 2
    assert not throttled.uncertain


@pytest.mark.asyncio
async def test_publish_denied_and_nonce_recovery(offer):
    event = Event(id=91, action="new", guild_id="123", user_id=None, offer_id=offer.id, created_at=utcnow())
    settings = GuildSettings(guild_id="123", channel_id="99")
    adapter = DiscordDelivery(SimpleNamespace(user=SimpleNamespace(id=2)))
    channel = SimpleNamespace(
        id=99, guild=SimpleNamespace(get_role=lambda role_id: None), send=AsyncMock(),
    )
    adapter._target = AsyncMock(return_value=channel)
    channel.send.side_effect = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Denied")
    with pytest.raises(DeliveryError, match="403") as denied:
        await adapter.publish(event, settings, offer)
    assert not denied.value.retryable and not denied.value.uncertain
    assert channel.send.await_args.kwargs["nonce"] == event_nonce(event.id)
    assert channel.send.await_args.kwargs["allowed_mentions"].to_dict() == {"parse": []}

    matching = offer_embed(offer, settings, event_id=event.id)
    misleading = discord.Embed().set_footer(text=f"{marker(event.id)}0")

    async def history(**parameters):
        assert parameters["limit"] == 200
        yield SimpleNamespace(id=1, author=SimpleNamespace(id=2), embeds=[misleading])
        yield SimpleNamespace(id=2, author=SimpleNamespace(id=83), embeds=[matching])
        yield SimpleNamespace(id=3, author=SimpleNamespace(id=2), embeds=[matching])

    channel.history = history
    assert await adapter.recover(event, settings, offer) == ("3", "99")
