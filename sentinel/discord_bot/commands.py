import logging
import sys

import discord
from discord import app_commands

from sentinel.models import DeliveryError

from .embeds import money
from .offer_views import OffersPager
from .permissions import NO_MENTIONS, admin_only, has_manage_guild
from .settings_views import ADMIN_REQUIRED, SettingsView, channel_problem, role_problem
from .text import clean, platform_name, tr


log = logging.getLogger(__name__)
FEED_SIZE = 25
HELP = {
    "offers": (
        "Angebote", "Offers",
        "`/free` **Alle aktuellen Angebote**\n`/steam`, `/epic`, `/gog` **Nach Store**\n`/upcoming` **Angekündigte Angebote**\n`/ending` **Endet innerhalb von 24 Stunden**\n`/search` **Nach Spieltitel suchen**\n`/history` **Verlauf**",
        "`/free` **All current offers**\n`/steam`, `/epic`, `/gog` **By store**\n`/upcoming` **Upcoming offers**\n`/ending` **Ends within 24 hours**\n`/search` **Search by title**\n`/history` **History**",
    ),
    "reminders": (
        "Erinnerungen", "Reminders",
        "Wähle unter einem Angebot **Erinnerung setzen** und entscheide, wann dich der Bot per Direktnachricht erinnern soll. Aktiviere dafür Direktnachrichten in Discord.",
        "Choose **Set reminder** under an offer and select when the bot should send a direct message. Enable direct messages in your Discord privacy settings.",
    ),
    "setup": (
        "Verwaltung", "Administration",
        "`/setup` **Einrichten**\n`/settings` **Alle Einstellungen**\n`/setchannel`, `/setrole`, `/platforms`, `/filters`, `/language` **Konfiguration**\n`/blacklist` **Begriffe sperren**\n`/test` **Testnachricht**\n`/scan` **Manueller Scan**\n`/status`, `/diagnostics` **Systemzustand**",
        "`/setup` **Set up**\n`/settings` **All settings**\n`/setchannel`, `/setrole`, `/platforms`, `/filters`, `/language` **Configuration**\n`/blacklist` **Block terms**\n`/test` **Send test**\n`/scan` **Manual scan**\n`/status`, `/diagnostics` **Health and sources**",
    ),
}


class HelpView(discord.ui.View):
    def __init__(self, language: str):
        super().__init__(timeout=240)
        self.language = language
        topics = discord.ui.Select(
            placeholder=tr(language, "Thema auswählen", "Choose a topic"),
            options=[
                discord.SelectOption(label=tr(language, *values[:2]), value=key)
                for key, values in HELP.items()
            ],
        )

        async def change_topic(interaction):
            await interaction.response.edit_message(embed=self.embed(topics.values[0]))

        topics.callback = change_topic
        self.add_item(topics)

    def embed(self, topic: str = "offers") -> discord.Embed:
        german, english, body_de, body_en = HELP[topic]
        return discord.Embed(
            title=f"FreeGames Sentinel · {tr(self.language, german, english)}",
            description=tr(self.language, body_de, body_en),
            color=0x517CEF,
        )


def register_commands(bot) -> None:
    tree = bot.tree

    async def settings_for(interaction):
        return await bot.db.get_settings(str(interaction.guild_id or interaction.user.id))

    async def finish(interaction, text: str):
        await interaction.edit_original_response(content=text, allowed_mentions=NO_MENTIONS)

    async def listings(interaction, *, status="active", platform=None, query=None):
        await interaction.response.defer(ephemeral=True, thinking=True)
        settings = await settings_for(interaction)

        async def fetch(offset):
            rows = await bot.db.list_offers(
                status=status,
                platform=platform,
                region=settings.region,
                currency=settings.currency,
                query=query,
                limit=FEED_SIZE + 1,
                offset=offset,
            )
            return rows[:FEED_SIZE], fetch if len(rows) > FEED_SIZE else None

        offers, more = await fetch(0)
        if not offers:
            await finish(interaction, tr(
                settings.language,
                f"Keine passenden Angebote für {settings.region} · {settings.currency}.",
                f"No matching offers for {settings.region} · {settings.currency}.",
            ))
            return
        view = OffersPager(offers, settings, fetch_more=more)
        await interaction.edit_original_response(embed=view.embed(), view=view, allowed_mentions=NO_MENTIONS)

    async def settings_menu(interaction, *, setup=False, section="language"):
        await interaction.response.defer(ephemeral=True, thinking=True)
        settings = await settings_for(interaction)
        snapshot = await bot.engine.status(region=current.region, currency=current.currency)
        platforms = sorted({
            platform for source in snapshot.get("sources", [])
            if source.get("enabled") for platform in source.get("platforms", [])
        })
        view = SettingsView(bot, settings, interaction.user.id, platforms, setup=setup, section=section)
        await interaction.edit_original_response(embed=view.embed(), view=view, allowed_mentions=NO_MENTIONS)

    @tree.command(name="free", description="Zeigt die aktuell verfügbaren Gratis-Angebote.")
    async def free(interaction: discord.Interaction):
        await listings(interaction)

    @tree.command(name="steam", description="Zeigt aktuelle Steam-Angebote.")
    async def steam(interaction: discord.Interaction):
        await listings(interaction, platform="steam")

    @tree.command(name="epic", description="Zeigt aktuelle Angebote aus dem Epic Games Store.")
    async def epic(interaction: discord.Interaction):
        await listings(interaction, platform="epic")

    @tree.command(name="gog", description="Zeigt aktuelle GOG-Angebote.")
    async def gog(interaction: discord.Interaction):
        await listings(interaction, platform="gog")

    @tree.command(name="upcoming", description="Zeigt bestätigte kommende Angebote.")
    async def upcoming(interaction: discord.Interaction):
        await listings(interaction, status="upcoming")

    @tree.command(name="ending", description="Zeigt Angebote, die in den nächsten 24 Stunden enden.")
    async def ending(interaction: discord.Interaction):
        await listings(interaction, status="ending")

    @tree.command(name="search", description="Sucht nach einem Spiel in aktuellen und vergangenen Angeboten.")
    @app_commands.describe(spielname="Vollständiger Name oder Teil des Namens")
    async def search(interaction: discord.Interaction, spielname: app_commands.Range[str, 1, 100]):
        wanted = spielname.strip()
        if not wanted:
            await interaction.response.send_message("Gib einen Spielnamen ein.", ephemeral=True)
            return
        await listings(interaction, status="all", query=wanted)

    @tree.command(name="history", description="Zeigt abgelaufene Angebote.")
    async def history(interaction: discord.Interaction):
        await listings(interaction, status="history")

    @tree.command(name="stats", description="Zeigt Angebote, potenzielle Ersparnis, Scans und Benachrichtigungen.")
    async def stats(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        settings = await settings_for(interaction)
        values = await bot.db.stats(settings.region, settings.currency, timezone=settings.timezone,
                                    guild_id=interaction.guild_id)
        language = settings.language
        savings = money(values.get("savings_minor", 0), settings.currency, language)
        embed = discord.Embed(
            title=tr(language, "Angebotsstatistik", "Offer statistics"),
            description=f"{settings.region} · {settings.currency}",
            color=0x517CEF,
        )
        for label, value in (
            (tr(language, "Aktiv", "Active"), values.get("active", 0)),
            (tr(language, "Heute gefunden", "Found today"), values.get("found_today", 0)),
            (tr(language, "Erfasst", "Recorded"), values.get("total", 0)),
            (tr(language, "Potenzielle Ersparnis", "Potential savings"), savings),
            (tr(language, "Quellenprüfungen erfolgreich", "Successful source checks"), values.get("scan_success", 0)),
            (tr(language, "Quellenprüfungen fehlgeschlagen", "Failed source checks"), values.get("scan_error", 0)),
        ):
            embed.add_field(name=label, value=str(value))
        if "messages_sent" in values:
            embed.add_field(name=tr(language, "Server-Benachrichtigungen gesendet", "Server notifications sent"),
                            value=str(values["messages_sent"]))
        await interaction.edit_original_response(embed=embed)

    @tree.command(name="help", description="Öffnet das interaktive Hilfemenü.")
    async def help_command(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        settings = await settings_for(interaction)
        view = HelpView(settings.language)
        await interaction.edit_original_response(embed=view.embed(), view=view)

    @tree.command(name="about", description="Zeigt Informationen zu FreeGames Sentinel.")
    async def about(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        settings = await settings_for(interaction)
        language = settings.language
        await interaction.edit_original_response(embed=discord.Embed(
            title="FreeGames Sentinel · 1.0.0",
            description=tr(
                language,
                "Spieleangebote für deinen Discord-Server. Einstellungen unter `/setup`, Befehle unter `/help`.",
                "Game offers for your Discord server. Configure with `/setup` and explore commands with `/help`.",
            ),
            color=0x517CEF,
        ))

    @tree.command(name="setup", description="Startet den interaktiven Assistenten für diesen Server.")
    @app_commands.guild_only()
    @admin_only
    async def setup(interaction: discord.Interaction):
        await settings_menu(interaction, setup=True)

    @tree.command(name="settings", description="Öffnet alle Einstellungen für diesen Server.")
    @app_commands.guild_only()
    @admin_only
    async def settings(interaction: discord.Interaction):
        await settings_menu(interaction)

    @tree.command(name="setchannel", description="Legt den Kanal für automatische Benachrichtigungen fest.")
    @app_commands.guild_only()
    @admin_only
    async def setchannel(interaction: discord.Interaction, kanal: discord.TextChannel):
        await interaction.response.defer(ephemeral=True, thinking=True)
        current = await settings_for(interaction)
        if problem := channel_problem(interaction.guild, kanal, current.language):
            await finish(interaction, problem)
            return
        await bot.db.update_settings(current.guild_id, {"channel_id": str(kanal.id)})
        await finish(interaction, tr(
            current.language, f"{kanal.mention} als Benachrichtigungskanal gespeichert.",
            f"{kanal.mention} saved as the notification channel.",
        ))

    @tree.command(name="setrole", description="Legt eine optionale Benachrichtigungsrolle fest oder entfernt sie.")
    @app_commands.describe(rolle="Ohne Rolle wird die bisherige Auswahl entfernt")
    @app_commands.guild_only()
    @admin_only
    async def setrole(interaction: discord.Interaction, rolle: discord.Role | None = None):
        await interaction.response.defer(ephemeral=True, thinking=True)
        current = await settings_for(interaction)
        if rolle and (problem := role_problem(interaction.guild, rolle, current.language)):
            await finish(interaction, problem)
            return
        await bot.db.update_settings(current.guild_id, {"role_id": str(rolle.id) if rolle else None})
        await finish(interaction, tr(
            current.language,
            "Benachrichtigungsrolle gespeichert." if rolle else "Benachrichtigungsrolle entfernt.",
            "Notification role saved." if rolle else "Notification role removed.",
        ))

    @tree.command(name="platforms", description="Wählt Plattformen für automatische Benachrichtigungen aus.")
    @app_commands.guild_only()
    @admin_only
    async def platforms(interaction: discord.Interaction):
        await settings_menu(interaction, section="platforms")

    @tree.command(name="filters", description="Konfiguriert die Angebotskategorien auf diesem Server.")
    @app_commands.guild_only()
    @admin_only
    async def filters(interaction: discord.Interaction):
        await settings_menu(interaction, section="kinds")

    @tree.command(name="language", description="Ändert die Sprache für diesen Server.")
    @app_commands.choices(sprache=[
        app_commands.Choice(name="Deutsch", value="de"),
        app_commands.Choice(name="English", value="en"),
    ])
    @app_commands.guild_only()
    @admin_only
    async def language(interaction: discord.Interaction, sprache: app_commands.Choice[str]):
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await bot.db.update_settings(str(interaction.guild_id), {"language": sprache.value})
        await finish(interaction, tr(result.language, "Sprache gespeichert.", "Language saved."))

    @tree.command(name="test", description="Sendet eine gekennzeichnete Testnachricht an den eingestellten Kanal.")
    @app_commands.guild_only()
    @admin_only
    async def test(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        current = await settings_for(interaction)
        try:
            await bot.delivery.test(current)
        except DeliveryError as exc:
            message = tr(current.language, "Test fehlgeschlagen.", "Test failed.") + f" {clean(exc, 200)}"
        else:
            message = tr(current.language, "Testnachricht gesendet.", "Test message sent.")
        await finish(interaction, message)

    @tree.command(name="scan", description="Prüft fällige Datenquellen sofort unter Beachtung der Ratenlimits.")
    @app_commands.guild_only()
    @admin_only
    async def scan(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        current = await settings_for(interaction)
        result = await bot.engine.scan(force=True)
        label = {
            "ok": tr(current.language, "Scan abgeschlossen.", "Scan completed."),
            "busy": tr(current.language, "Ein Scan läuft bereits.", "A scan is already running."),
            "cooldown": tr(current.language, "Derzeit ist keine Quellenabfrage fällig.", "No source check is due yet."),
            "degraded": tr(current.language, "Scan mit Quellenfehlern abgeschlossen.", "Scan completed with source errors."),
        }.get(result.get("status"), tr(current.language, "Scan verarbeitet.", "Scan processed."))
        await finish(interaction, tr(
            current.language,
            f"{label} Quellen geprüft {result.get('checked', 0)} · Angebote bestätigt {result.get('accepted', 0)} · Fehler {result.get('failed', 0)}",
            f"{label} Sources checked {result.get('checked', 0)} · Offers verified {result.get('accepted', 0)} · Errors {result.get('failed', 0)}",
        ))

    @tree.command(name="status", description="Zeigt den Zustand von Discord und sämtlichen Datenquellen.")
    @app_commands.guild_only()
    @admin_only
    async def status(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        current = await settings_for(interaction)
        snapshot = await bot.engine.status()
        language = current.language
        discord_label = tr(language, "verbunden", "connected") if snapshot["discord_connected"] else tr(language, "getrennt", "disconnected")
        lines, omitted = [], 0
        for source in snapshot.get("sources", []):
            platforms = ", ".join(platform_name(p) for p in source.get("platforms", []))
            label = clean(source.get("name", platforms), 70)
            state = clean(source.get("state", "?"), 40)
            elapsed = f" · {int(source['elapsed_ms'])} ms" if source.get("elapsed_ms") is not None else ""
            count = f" · {source['count']}" if source.get("count") is not None else ""
            error = f" · {clean(source['error'], 110)}" if source.get("error") else ""
            line = f"**{label}** · {state}{elapsed}{count}{error}"
            if sum(len(item) + 1 for item in lines) + len(line) > 3700:
                omitted += 1
            else:
                lines.append(line)
        if omitted:
            lines.append(tr(language, f"Weitere Datenquellen im Dashboard ({omitted}).", f"More sources in the dashboard ({omitted})."))
        title = tr(language, "Systemstatus", "System status")
        subtitle = (f"Discord · {discord_label}\nSentinel · {clean(snapshot.get('state', '?'), 50)}"
                    f" · {current.region}/{current.currency}")
        await interaction.edit_original_response(embed=discord.Embed(
            title=title, description=subtitle + "\n\n" + "\n".join(lines), color=0x517CEF,
        ))

    @tree.command(name="diagnostics", description="Zeigt technische Diagnoseinformationen.")
    @app_commands.guild_only()
    @admin_only
    async def diagnostics(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        current = await settings_for(interaction)
        language = current.language
        snapshot = await bot.engine.status(region=current.region, currency=current.currency)
        registered = tr(language, "registriert", "registered") if bot.commands_synced else tr(language, "ausstehend", "pending")
        gateway = tr(language, "verbunden", "connected") if snapshot["discord_connected"] else tr(language, "getrennt", "disconnected")
        uptime = snapshot.get("uptime_seconds", 0)
        scan_at = clean(snapshot.get("last_scan_at") or "—", 60)
        next_scan = clean(snapshot.get("next_scan_at") or "—", 60)
        await finish(interaction, "\n".join((
            f"FreeGames Sentinel 1.0.0 · Python {sys.version_info.major}.{sys.version_info.minor} · discord.py {discord.__version__}",
            f"Discord Gateway · {gateway} · Slash-Commands · {registered}",
            f"Sentinel · {clean(snapshot.get('state', '?'), 40)} · Uptime {int(uptime)} s",
            tr(language, f"Letzter Scan {scan_at} · Nächster Scan {next_scan}", f"Last scan {scan_at} · Next scan {next_scan}"),
            tr(language, f"Versandfehler {snapshot.get('outbox', {}).get('failed', 0)} · Unklar {snapshot.get('outbox', {}).get('review', 0)}",
               f"Delivery failures {snapshot.get('outbox', {}).get('failed', 0)} · Unclear {snapshot.get('outbox', {}).get('review', 0)}"),
            f"{current.region} · {current.currency} · {clean(current.timezone, 64)}",
        )))

    blacklist = app_commands.Group(
        name="blacklist", description="Verwaltet die Sperrliste für automatische Nachrichten.",
        guild_only=True, default_permissions=discord.Permissions(manage_guild=True),
    )

    @blacklist.command(name="list", description="Zeigt die Sperrliste dieses Servers.")
    @app_commands.check(has_manage_guild)
    async def blacklist_list(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        current = await settings_for(interaction)
        if not current.blacklist:
            await finish(interaction, tr(current.language, "Die Sperrliste ist leer.", "The blacklist is empty."))
            return
        first = True
        batch = ""
        for term in current.blacklist:
            line = f"• {clean(term, 150)}\n"
            if len(batch) + len(line) > 1800:
                if first:
                    await finish(interaction, batch)
                    first = False
                else:
                    await interaction.followup.send(batch, ephemeral=True, allowed_mentions=NO_MENTIONS)
                batch = ""
            batch += line
        if first:
            await finish(interaction, batch)
        elif batch:
            await interaction.followup.send(batch, ephemeral=True, allowed_mentions=NO_MENTIONS)

    async def edit_blacklist(interaction, begriff, *, add):
        await interaction.response.defer(ephemeral=True, thinking=True)
        term = begriff.strip().casefold()
        guild_id = str(interaction.guild_id)
        async with bot.blacklist_lock:
            current = await bot.db.get_settings(guild_id)
            language = current.language
            if not term or len(term) > 100 or not term.isprintable():
                await finish(interaction, tr(language, "Gib einen Begriff mit 1–100 Zeichen ein.", "Enter a term of 1–100 characters."))
                return
            items = current.blacklist
            if add and term not in items:
                if len(items) >= 100:
                    await finish(interaction, tr(language, "Die Sperrliste ist voll.", "The blacklist is full."))
                    return
                items = [*items, term]
            if not add:
                items = [value for value in items if value != term]
            await bot.db.update_settings(guild_id, {"blacklist": items})
        await finish(interaction, tr(language, "Sperrliste gespeichert.", "Blacklist saved."))

    @blacklist.command(name="add", description="Sperrt einen Spielnamen oder Begriff.")
    @app_commands.check(has_manage_guild)
    async def blacklist_add(interaction: discord.Interaction, begriff: app_commands.Range[str, 1, 100]):
        await edit_blacklist(interaction, begriff, add=True)

    @blacklist.command(name="remove", description="Entfernt einen Begriff aus der Sperrliste.")
    @app_commands.check(has_manage_guild)
    async def blacklist_remove(interaction: discord.Interaction, begriff: app_commands.Range[str, 1, 100]):
        await edit_blacklist(interaction, begriff, add=False)

    tree.add_command(blacklist)

    @tree.error
    async def command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, (app_commands.CheckFailure, app_commands.NoPrivateMessage)):
            message = ADMIN_REQUIRED
        else:
            log.error("Discord slash command failed (%s)", type(getattr(error, "original", error)).__name__)
            message = "Der Befehl ist fehlgeschlagen. Prüfe /diagnostics oder versuche es erneut."
        if interaction.response.is_done():
            await finish(interaction, message)
        else:
            await interaction.response.send_message(message, ephemeral=True, allowed_mentions=NO_MENTIONS)
