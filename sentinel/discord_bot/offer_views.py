import logging
import re
from datetime import datetime, timedelta

import discord

from sentinel.models import GuildSettings, Offer, utcnow

from .embeds import is_expired, offer_embed
from .permissions import NO_MENTIONS
from .text import clean, https_url, tr


log = logging.getLogger(__name__)


class OfferAction(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"sentinel:(?P<action>info|remind):(?P<offer>[1-9][0-9]{0,18}):(?P<language>de|en)",
):
    def __init__(self, action: str, offer_id: int, language: str):
        language = "en" if language == "en" else "de"
        self.action = action
        self.offer_id = offer_id
        self.language = language
        super().__init__(
            discord.ui.Button(
                label=tr(language, "Spielinformationen", "Game details")
                if action == "info"
                else tr(language, "Erinnerung setzen", "Set reminder"),
                custom_id=f"sentinel:{action}:{offer_id}:{language}",
                emoji="ℹ️" if action == "info" else "🔔",
                style=discord.ButtonStyle.secondary,
                row=0,
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str]):
        return cls(match["action"], int(match["offer"]), match["language"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = interaction.client.db
        try:
            offer = await db.get_offer(self.offer_id)
            settings = (
                await db.get_settings(str(interaction.guild_id))
                if interaction.guild_id
                else GuildSettings(guild_id=str(interaction.user.id), language=self.language)
            )
            language = settings.language
            if offer is None:
                await interaction.edit_original_response(
                    content=tr(language, "Angebot nicht gefunden.", "Offer unavailable.")
                )
                return
            if self.action == "info":
                await interaction.edit_original_response(
                    embed=offer_embed(offer, settings, details=True),
                    allowed_mentions=NO_MENTIONS,
                )
                return

            choices = reminder_choices(offer, language) if settings.reminders else []
            if not choices:
                await interaction.edit_original_response(
                    content=tr(
                        language,
                        "Für dieses Angebot ist aktuell keine Erinnerung möglich.",
                        "You cannot set a reminder for this offer right now.",
                    )
                )
                return
            await interaction.edit_original_response(
                content=tr(
                    language,
                    "Wann möchtest du eine Discord-Direktnachricht erhalten? Deine Privatsphäre-Einstellungen müssen Direktnachrichten zulassen.",
                    "When should I send you a Discord DM? Your privacy settings must allow direct messages.",
                ),
                view=ReminderView(offer.id, interaction.user.id, language, choices),
            )
        except Exception as exc:
            log.error("Offer action failed (%s)", type(exc).__name__)
            await interaction.edit_original_response(
                content=tr(self.language, "Aktion fehlgeschlagen. Versuche es erneut.", "Action failed. Try again.")
            )


def reminder_choices(offer: Offer, language: str) -> list[tuple[str, str, datetime]]:
    if is_expired(offer):
        return []
    now = utcnow()
    options = []
    if offer.starts_at and offer.starts_at > now:
        options.append(("start", tr(language, "Zum Beginn", "When available"), offer.starts_at))
    if offer.ends_at:
        for key, offset, name in (
            ("24h", timedelta(hours=24), tr(language, "24 Stunden vor Ablauf", "24 hours before expiry")),
            ("1h", timedelta(hours=1), tr(language, "1 Stunde vor Ablauf", "1 hour before expiry")),
            ("5m", timedelta(minutes=5), tr(language, "5 Minuten vor Ablauf", "5 minutes before expiry")),
        ):
            due = offer.ends_at - offset
            if due > now:
                options.append((key, name, due))
    return options


class ReminderView(discord.ui.View):
    def __init__(self, offer_id: int, user_id: int, language: str, choices: list[tuple[str, str, datetime]]):
        super().__init__(timeout=180)
        self.offer_id = offer_id
        self.user_id = user_id
        self.language = language
        select = discord.ui.Select(
            placeholder=tr(language, "Erinnerungszeit wählen", "Choose a reminder time"),
            options=[discord.SelectOption(label=label, value=key) for key, label, _ in choices],
        )

        async def submit(interaction: discord.Interaction) -> None:
            if interaction.user.id != self.user_id:
                await interaction.response.send_message(
                    tr(language, "Diese Auswahl gehört einem anderen Nutzer.", "This choice belongs to another user."),
                    ephemeral=True,
                )
                return
            await interaction.response.defer()
            db = interaction.client.db
            offer = await db.get_offer(self.offer_id)
            allowed = True
            if interaction.guild_id:
                settings = await db.get_settings(str(interaction.guild_id))
                allowed = settings.reminders
            times = {key: due for key, _, due in reminder_choices(offer, language)} if offer and allowed else {}
            due = times.get(select.values[0])
            if due is None:
                await interaction.edit_original_response(
                    content=tr(language, "Dieser Zeitpunkt ist nicht mehr verfügbar.", "This time is no longer available."),
                    view=None,
                )
                return
            saved = await db.set_reminder(str(self.user_id), offer.id, due, language)
            if saved is False:
                await interaction.edit_original_response(
                    content=tr(language, "Für dieses Angebot ist bereits eine Erinnerung eingeplant.", "A reminder for this offer is already queued."),
                    view=None,
                )
                return
            formatted = discord.utils.format_dt(due, style="F")
            await interaction.edit_original_response(
                content=tr(
                    language,
                    f"Erinnerung für **{clean(offer.title, 150)}** gespeichert. {formatted}",
                    f"Reminder set for **{clean(offer.title, 150)}**. {formatted}",
                ),
                view=None,
                allowed_mentions=NO_MENTIONS,
            )
            self.stop()

        select.callback = submit
        self.add_item(select)

    async def on_error(self, interaction, error, item):
        log.error("Reminder selection failed (%s)", type(error).__name__)
        message = tr(
            self.language,
            "Die Erinnerung konnte nicht gespeichert werden. Versuche es erneut.",
            "The reminder could not be saved. Try again.",
        )
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


def add_offer_buttons(
    view: discord.ui.View,
    offer: Offer,
    settings: GuildSettings,
    *,
    action: str | None = None,
) -> None:
    language = settings.language
    url = https_url(offer.url)
    closed = action == "expired" or is_expired(offer)
    has_started = offer.starts_at is None or offer.starts_at <= utcnow()
    claimable = offer.kind in {"free_to_keep", "giveaway", "free_dlc", "subscription_reward"}
    if url and claimable and not closed and has_started and offer.available:
        view.add_item(discord.ui.Button(
            label=tr(language, "Jetzt abholen", "Claim now"),
            emoji="🎁", url=url, row=0,
        ))
    view.add_item(OfferAction("info", offer.id, language))
    if settings.reminders and action != "reminder" and not closed and reminder_choices(offer, language):
        view.add_item(OfferAction("remind", offer.id, language))
    if url:
        view.add_item(discord.ui.Button(
            label=tr(language, "Store öffnen", "Open store"),
            emoji="🏪", url=url, row=0,
        ))


def offer_view(offer: Offer, settings: GuildSettings, *, action: str | None = None) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    add_offer_buttons(view, offer, settings, action=action)
    return view


class OffersPager(discord.ui.View):
    def __init__(self, offers: list[Offer], settings: GuildSettings, *, fetch_more=None):
        super().__init__(timeout=240)
        self.offers = offers
        self.settings = settings
        self.index = 0
        self.fetch_more = fetch_more
        self.build()

    def build(self) -> None:
        self.clear_items()
        add_offer_buttons(self, self.offers[self.index], self.settings)
        if len(self.offers) <= 1 and not self.fetch_more:
            return
        language = self.settings.language
        self.add_item(discord.ui.Button(
            label=f"{self.index + 1} / {len(self.offers)}{'+' if self.fetch_more else ''}",
            disabled=True, row=1,
        ))
        for change, label in ((-1, tr(language, "Zurück", "Back")), (1, tr(language, "Weiter", "Next"))):
            page = self.index + change
            has_target = 0 <= page < len(self.offers) or (page == len(self.offers) and self.fetch_more)
            button = discord.ui.Button(label=label, row=1, disabled=not has_target)

            async def select(interaction: discord.Interaction, target=page):
                if target >= len(self.offers) and self.fetch_more:
                    await interaction.response.defer()
                    more, fetch_more = await self.fetch_more(len(self.offers))
                    self.offers.extend(more)
                    self.fetch_more = fetch_more
                self.index = min(target, len(self.offers) - 1)
                self.build()
                if interaction.response.is_done():
                    await interaction.edit_original_response(embed=self.embed(), view=self)
                else:
                    await interaction.response.edit_message(embed=self.embed(), view=self)

            button.callback = select
            self.add_item(button)

    def embed(self) -> discord.Embed:
        return offer_embed(self.offers[self.index], self.settings)
