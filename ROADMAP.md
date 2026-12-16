# Roadmap

Diese Roadmap ist ein Vorschlag für die weitere Entwicklung. Prioritäten und Versionen können sich ändern; sie sind keine verbindlichen Veröffentlichungstermine.

## Phase 1 — 1.0.x: Stabilität und Open-Source-Start

- [ ] Projektlizenz und Drittanbieterhinweise prüfen, private Daten sowie Git-Verlauf kontrollieren.
- [ ] GitHub-Repository veröffentlichen und private Schwachstellenmeldungen aktivieren.
- [ ] Automatisierte Tests auf GitHub Actions unter Windows und Linux erfolgreich ausführen.
- [ ] Live-Test mit einem echten Discord-Testserver: Befehlsregistrierung, `/setup`, `/test`, `/free`, Versand, Neustart und Duplikatschutz.
- [ ] Slash-Command-Timeouts, fehlende Berechtigungen und Teilausfälle gezielt prüfen.
- [ ] Docker- und Linux-Hosting praktisch testen, inklusive Neustart und Wiederherstellung.

## Phase 2 — 1.1: bessere Abdeckung und Bedienung

- [ ] Weitere zuverlässige regionale Angebote für Steam, Epic und GOG untersuchen.
- [ ] Verifizierbare GOG-Startseiten-Giveaways und regionale itch.io-Preisangaben evaluieren.
- [ ] Nutzerfreundlichere Diagnose bei fehlenden Angeboten und Quellenausfällen entwickeln.
- [ ] Dashboard-Filter, Barrierefreiheit und mobile Darstellung verbessern.
- [ ] Deutsche und englische Dokumentation sowie Laufzeitübersetzungen ausbauen.

## Phase 3 — 1.2 und später: zusätzliche Plattformen

- [ ] Öffentliche, zulässige und belastbare Datenquellen für Ubisoft Connect, EA app, Microsoft/Xbox, PlayStation, Nintendo, Fanatical, Humble und Prime Gaming untersuchen.
- [ ] Nur Plattformen integrieren, für die Preise, Region und Angebotstyp zuverlässig verifiziert und Tests erstellt werden können.
- [ ] Bei Bedarf Abonnementangebote getrennt kennzeichnen und standardmäßig deaktiviert lassen.
- [ ] Optional einen Windows-Build und Raspberry-Pi-Betrieb erproben.

## Entscheidungskriterien

Neue Funktionen müssen nachweislich funktionieren, vorhandene Sicherheit und Datenschutz bewahren, Rate Limits respektieren und automatisierte Regressionstests besitzen. Kein Provider wird als unterstützt beworben, bevor seine Daten zuverlässig ausgewertet werden können.

Vorschläge sind über ein GitHub-Issue willkommen. Die aktuelle Abdeckung steht in [PROVIDERS.md](PROVIDERS.md), veröffentlichte Änderungen im [CHANGELOG.md](CHANGELOG.md).
