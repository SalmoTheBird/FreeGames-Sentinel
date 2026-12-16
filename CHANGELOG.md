# Changelog

Wesentliche Änderungen an FreeGames Sentinel werden hier festgehalten. Das Projekt orientiert sich an [Semantic Versioning](https://semver.org/) und dem Aufbau von [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Hinzugefügt
- Dokumentation für Mitwirkende, Sicherheitsrichtlinie, Verhaltenskodex und Roadmap.
- GitHub-Actions-Konfiguration für automatisierte Tests unter Windows und Linux sowie Issue- und Pull-Request-Vorlagen.

## [1.0.0] – 2026-12-16

Codename: **OVERWATCH**. Datum und Funktionsumfang entsprechen dem vorhandenen Projektabschlussbericht; dies setzt keinen bereits veröffentlichten GitHub-Release voraus.

### Hinzugefügt
- Asynchroner Scanner für Steam, Epic Games Store, GOG und itch.io (USD-Profil), mit GamerPower als zusätzlicher Bestätigung.
- Validierung von Preis, Region, Währung, Store-Identität, Angebotstyp und verfügbaren Zeitgrenzen.
- Discord-Slash-Befehle, interaktive Einrichtung, konfigurierbare Embeds und optionale Erinnerungen.
- Persistenter Nachrichtenversand mit Duplikatschutz und Zustandsverfolgung.
- Lokales Dashboard für Angebote, Quellenstatus, Einstellungen, Analysen und Logs.
- SQLite-Migrationen, rotierende Sicherungen und Wiederherstellung.
- Windows-Installations- und Startskripte sowie Docker- und systemd-Konfiguration.
- Dokumentation der Datenquellen und Installationsschritte.

### Bekannte Einschränkungen zum Stand des Abschlussberichts
- Live-Discord-Tests mit echtem Token waren noch offen; automatisierte Discord-Tests verwendeten Transportattrappen.
- GOG-Giveaways ohne bestätigten Katalogpreis und nicht aufgelöste Epic-Mystery-Angebote werden nicht veröffentlicht.
- Reguläre Gratis-Kataloge sind begrenzte Ausschnitte. itch.io benötigt ein USD-Profil.
- Weitere Plattformen sind als nicht verfügbar gekennzeichnet. Docker, Linux und Raspberry Pi waren noch nicht als Dienste praktisch getestet.

Siehe [ABSCHLUSSBERICHT.md](ABSCHLUSSBERICHT.md) und [PROVIDERS.md](PROVIDERS.md) für den dokumentierten Ausgangsstand. Spätere Änderungen müssen anhand tatsächlich durchgeführter Tests ergänzt werden.
