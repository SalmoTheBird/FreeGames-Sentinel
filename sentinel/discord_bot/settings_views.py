import logging
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord

from sentinel.models import DeliveryError, GuildSettings

from .permissions import NO_MENTIONS, channel_permissions, has_manage_guild
from .text import KINDS, clean, kind_name, platform_name, tr


log = logging.getLogger(__name__)
ADMIN_REQUIRED = "Dafür ist die Discord-Berechtigung „Server verwalten“ erforderlich."
CHANNEL_TYPES = [discord.ChannelType.text, discord.ChannelType.news]
SECTIONS = (
    ("language", "Sprache", "Language"),
    ("locale", "Region, Währung und Zeitzone", "Region, currency and time zone"),
    ("channel", "Benachrichtigungskanal", "Notification channel"),
    ("platforms", "Gaming-Plattformen", "Game platforms"),
    ("kinds", "Angebotskategorien", "Offer types"),
    ("role", "Benachrichtigungsrolle", "Notification role"),
    ("reminders", "Benachrichtigungen und Erinnerungen", "Notifications and reminders"),
    ("design", "Nachrichtendesign", "Message design"),
    ("test", "Test und Abschluss", "Test and finish"),
)
EVENT_FIELDS = (
    ("enabled", "Automatische Nachrichten", "Automatic announcements"),
    ("notify_upcoming", "Kommende Angebote", "Upcoming offers"),
    ("notify_end24", "Ende in 24 Stunden", "Ends in 24 hours"),
    ("notify_end1", "Ende in 1 Stunde", "Ends in 1 hour"),
    ("notify_extended", "Verlängerungen", "Extensions"),
    ("mark_expired", "Originalnachricht bei Ablauf aktualisieren", "Mark original message as expired"),
    ("weekly", "Wochenübersicht", "Weekly digest"),
    ("reminders", "Persönliche Erinnerungen per Direktnachricht", "Personal reminders by direct message"),
)


def channel_problem(guild: discord.Guild | None, channel, language: str) -> str | None:
    if not guild or not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id:
        return tr(language, "Wähle einen Textkanal dieses Servers.", "Choose a text channel in this server.")
    if missing := channel_permissions(channel):
        labels = ", ".join(missing)
        return tr(language, f"Bot-Berechtigungen fehlen. {labels}", f"Bot permissions are missing. {labels}")
    return None


def role_problem(guild: discord.Guild | None, role: discord.Role, language: str) -> str | None:
    if not guild or role.guild.id != guild.id or role.is_default():
        return tr(
            language,
            "Wähle eine Benachrichtigungsrolle dieses Servers. Die Standardrolle kann nicht verwendet werden.",
            "Choose a notification role in this server. The default role is unavailable.",
        )
    if not role.mentionable:
        return tr(
            language,
            "Aktiviere für diese Rolle in Discord „Erwähnung durch jeden erlauben“ oder wähle eine andere Rolle.",
            "Enable role mentions for this role in Discord or choose another role.",
        )
    return None


class LocaleModal(discord.ui.Modal):
    def __init__(self, wizard: "SettingsView"):
        language = wizard.language
        super().__init__(title=tr(language, "Standort ändern", "Change location"), timeout=180)
        self.wizard = wizard
        self.region = discord.ui.TextInput(
            label=tr(language, "Regionscode, z. B. AT", "Region code, e.g. AT"),
            default=wizard.value("region"), min_length=2, max_length=2,
        )
        self.currency = discord.ui.TextInput(
            label=tr(language, "Währung, z. B. EUR", "Currency, e.g. EUR"),
            default=wizard.value("currency"), min_length=3, max_length=3,
        )
        self.timezone = discord.ui.TextInput(
            label=tr(language, "IANA-Zeitzone, z. B. Europe/Vienna", "IANA time zone, e.g. Europe/Vienna"),
            default=wizard.value("timezone"), min_length=2, max_length=64,
        )
        for field in (self.region, self.currency, self.timezone):
            self.add_item(field)

    async def on_submit(self, interaction):
        if not await self.wizard.interaction_check(interaction):
            return
        region = self.region.value.strip().upper()
        currency = self.currency.value.strip().upper()
        timezone = self.timezone.value.strip()
        try:
            if not re.fullmatch(r"[A-Z]{2}", region) or not re.fullmatch(r"[A-Z]{3}", currency):
                raise ValueError
            ZoneInfo(timezone)
            GuildSettings.model_validate(self.wizard.original.model_dump() | {
                "region": region, "currency": currency, "timezone": timezone,
            })
        except (ValueError, ZoneInfoNotFoundError):
            await interaction.response.send_message(
                tr(
                    self.wizard.language,
                    "Überprüfe Regionscode, Währung und IANA-Zeitzone.",
                    "Check the region code, currency and IANA time zone.",
                ),
                ephemeral=True,
            )
            return
        self.wizard.changes.update(region=region, currency=currency, timezone=timezone)
        await self.wizard.refresh(interaction)


class SettingsView(discord.ui.View):
    def __init__(
        self, bot, original: GuildSettings, owner_id: int, platforms: list[str], *,
        setup: bool = False, section: str = "language",
    ):
        super().__init__(timeout=480)
        self.bot = bot
        self.original = original
        self.owner_id = owner_id
        self.platforms = platforms
        self.setup = setup
        self.section = section
        self.changes = {}
        self.note = ""
        self.build()

    def value(self, key: str):
        return self.changes.get(key, getattr(self.original, key))

    @property
    def language(self) -> str:
        return self.value("language")

    async def interaction_check(self, interaction) -> bool:
        if not has_manage_guild(interaction) or str(interaction.guild_id) != self.original.guild_id:
            await interaction.response.send_message(
                tr(self.language, ADMIN_REQUIRED, "The Manage Server permission is required."),
                ephemeral=True,
            )
            return False
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                tr(self.language, "Öffne dein eigenes Einstellungsmenü.", "Open your own settings menu."),
                ephemeral=True,
            )
            return False
        return True

    def preview(self) -> GuildSettings:
        return GuildSettings.model_validate(self.original.model_dump() | self.changes)

    def embed(self) -> discord.Embed:
        language = self.language
        section_info = next(item for item in SECTIONS if item[0] == self.section)
        title = tr(language, *section_info[1:])
        if self.setup:
            title = f"{SECTIONS.index(section_info) + 1}/{len(SECTIONS)} · {title}"
        title = f"{title} · FreeGames Sentinel"
        channel = f"<#{self.value('channel_id')}>" if self.value("channel_id") else tr(language, "Keiner", "None")
        role = f"<@&{self.value('role_id')}>" if self.value("role_id") else tr(language, "Keine", "None")
        description = {
            "language": tr(language, "Sprache für Antworten und Meldungen dieses Servers auswählen.", "Select the language for this server’s responses and announcements."),
            "locale": f"**{self.value('region')} · {self.value('currency')} · {clean(self.value('timezone'), 64)}**",
            "channel": tr(language, f"Aktueller Kanal · {channel}", f"Current channel · {channel}"),
            "platforms": tr(language, "Wähle aktive Plattformen. Die übrigen Datenquellen stehen unter /status.", "Select active platforms. See /status for the full list of sources."),
            "kinds": tr(language, "Wähle die Kategorien für automatische Benachrichtigungen.", "Select the categories for automatic announcements."),
            "role": tr(language, f"Aktuelle Rolle · {role}. Optional. Die Rolle muss erwähnbar sein.", f"Current role · {role}. Optional. The role must be mentionable."),
            "reminders": tr(language, "Aktiviere die Ereignisse und Erinnerungen für diesen Server.", "Enable the events and reminders for this server."),
            "design": tr(language, "Ausführlich zeigt ein großes Cover und Details. Kompakt zeigt ein kleines Cover.", "Detailed shows large cover art and more fields. Compact uses a small cover."),
            "test": tr(language, f"Sende eine technische Testnachricht an {channel} und speichere die Einstellungen.", f"Send a system test message to {channel} and save settings."),
        }[self.section]
        if self.section == "platforms" and not self.platforms:
            description = tr(language, "Momentan sind keine Datenquellen aktiviert.", "No sources are currently enabled.")
        if self.note:
            description += f"\n\n{self.note}"
        return discord.Embed(title=title, description=description, color=0x517CEF)

    async def refresh(self, interaction: discord.Interaction, note: str = ""):
        self.note = note
        self.build()
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=self.embed(), view=self, allowed_mentions=NO_MENTIONS)
        else:
            await interaction.response.edit_message(embed=self.embed(), view=self, allowed_mentions=NO_MENTIONS)

    def build(self):
        self.clear_items()
        language = self.language
        section = self.section
        if section == "language":
            self.select("language", [("de", "Deutsch"), ("en", "English")])
        elif section == "locale":
            async def open_locale(interaction):
                await interaction.response.send_modal(LocaleModal(self))
            self.button(tr(language, "Standort ändern", "Change location"), open_locale, row=0)
        elif section == "channel":
            select = discord.ui.ChannelSelect(
                channel_types=CHANNEL_TYPES,
                placeholder=tr(language, "Textkanal auswählen", "Select a text channel"),
                row=0,
            )

            async def choose_channel(interaction):
                channel_id = select.values[0].id
                channel = interaction.guild.get_channel(channel_id)
                if message := channel_problem(interaction.guild, channel, self.language):
                    await interaction.response.send_message(message, ephemeral=True)
                    return
                self.changes["channel_id"] = str(channel_id)
                await self.refresh(interaction)

            select.callback = choose_channel
            self.add_item(select)
        elif section == "platforms" and self.platforms:
            self.select("platforms", [(key, platform_name(key)) for key in self.platforms], multi=True)
        elif section == "kinds":
            self.select("kinds", [(key, kind_name(key, language)) for key in KINDS], multi=True)
        elif section == "role":
            select = discord.ui.RoleSelect(placeholder=tr(language, "Rolle auswählen", "Select a role"), row=0)

            async def choose_role(interaction):
                role = select.values[0]
                if message := role_problem(interaction.guild, role, self.language):
                    await interaction.response.send_message(message, ephemeral=True)
                    return
                self.changes["role_id"] = str(role.id)
                await self.refresh(interaction)

            async def clear_role(interaction):
                self.changes["role_id"] = None
                await self.refresh(interaction)

            select.callback = choose_role
            self.add_item(select)
            self.button(tr(language, "Rolle entfernen", "Remove role"), clear_role, row=1)
        elif section == "reminders":
            self.select("events", [(key, tr(language, de, en)) for key, de, en in EVENT_FIELDS], multi=True)
        elif section == "design":
            self.select("design", [
                ("rich", tr(language, "Ausführlich", "Detailed")),
                ("compact", tr(language, "Kompakt", "Compact")),
            ])
        elif section == "test":
            self.button(tr(language, "Test senden", "Send test"), self.send_test, row=0)

        if self.setup:
            index = next(i for i, item in enumerate(SECTIONS) if item[0] == section)
            if index > 0:
                self.button(tr(language, "Zurück", "Back"), self.go_to(SECTIONS[index - 1][0]), row=4)
            if index + 1 < len(SECTIONS):
                self.button(tr(language, "Weiter", "Next"), self.go_to(SECTIONS[index + 1][0]), row=4)
        else:
            self.select("section", [(key, tr(language, de, en)) for key, de, en in SECTIONS], row=3)
        if not self.setup or section == "test":
            self.button(tr(language, "Speichern", "Save"), self.save, row=4, style=discord.ButtonStyle.success)
        self.button(tr(language, "Abbrechen", "Cancel"), self.cancel, row=4)

    def go_to(self, section):
        async def navigate(interaction):
            self.section = section
            await self.refresh(interaction)
        return navigate

    def button(self, label, callback, *, row, style=discord.ButtonStyle.secondary):
        button = discord.ui.Button(label=label, style=style, row=row)
        button.callback = callback
        self.add_item(button)

    def select(self, key, values, *, row=0, multi=False):
        language = self.language
        if key == "events":
            picked = {event_key for event_key, _, _ in EVENT_FIELDS if self.value(event_key)}
        elif key == "section":
            picked = {self.section}
        elif multi:
            picked = set(self.value(key))
        else:
            picked = {self.value(key)}
        component = discord.ui.Select(
            placeholder=tr(language, "Abschnitt öffnen", "Open section") if key == "section"
            else tr(language, "Auswählen", "Select"),
            options=[
                discord.SelectOption(label=label, value=value, default=value in picked)
                for value, label in values[:25]
            ],
            min_values=0 if multi else 1,
            max_values=min(len(values), 25) if multi else 1,
            row=row,
        )

        async def choose(interaction):
            if key == "events":
                self.changes.update({event_key: event_key in component.values for event_key, _, _ in EVENT_FIELDS})
            elif key == "section":
                self.section = component.values[0]
            else:
                self.changes[key] = component.values if multi else component.values[0]
            await self.refresh(interaction)

        component.callback = choose
        self.add_item(component)

    async def send_test(self, interaction):
        await interaction.response.defer()
        try:
            await self.bot.delivery.test(self.preview())
        except DeliveryError as exc:
            note = tr(self.language, "Test fehlgeschlagen.", "Test failed.") + f" {clean(exc, 200)}"
        else:
            note = tr(self.language, "Testnachricht gesendet.", "Test message sent.")
        await self.refresh(interaction, note)

    async def save(self, interaction):
        await interaction.response.defer()
        if self.setup:
            channel_id = self.value("channel_id")
            channel = interaction.guild.get_channel(int(channel_id)) if channel_id else None
            if problem := channel_problem(interaction.guild, channel, self.language):
                self.section = "channel"
                await self.refresh(interaction, problem)
                return
        try:
            await self.bot.db.update_settings(self.original.guild_id, self.changes)
        except ValueError:
            await self.refresh(interaction, tr(self.language, "Überprüfe die Einstellungen.", "Check the settings."))
            return
        await interaction.edit_original_response(
            content=tr(self.language, "Einstellungen gespeichert.", "Settings saved."),
            embed=None, view=None, allowed_mentions=NO_MENTIONS,
        )
        self.stop()

    async def cancel(self, interaction):
        await interaction.response.edit_message(
            content=tr(self.language, "Einrichtung abgebrochen.", "Setup cancelled."),
            embed=None, view=None, allowed_mentions=NO_MENTIONS,
        )
        self.stop()

    async def on_error(self, interaction, error, item):
        log.error("Discord settings interaction failed (%s)", type(error).__name__)
        message = tr(self.language, "Änderung fehlgeschlagen. Versuche es erneut.", "Change failed. Try again.")
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
