# Sicherheitsrichtlinie

## Unterstützte Versionen

| Version | Sicherheitsmeldungen |
| --- | --- |
| 1.0.x | Zur Meldung vorgesehen |
| Ältere Entwicklungsstände | Kein zugesicherter Support |

Die Tabelle beschreibt den vorgesehenen Umfang, keine Garantie für Updates oder feste Reaktionszeiten.

## Schwachstellen vertraulich melden

Öffne im GitHub-Repository **Security → Advisories → Report a vulnerability**, sofern private Schwachstellenmeldungen aktiviert sind. Nutze keinen öffentlichen Issue, Pull Request oder Discord-Kanal für vertrauliche Details.

Falls die Funktion nicht verfügbar ist, bitte die Projektleitung in einem öffentlichen Issue ausschließlich um einen privaten Kontaktweg, ohne die Schwachstelle oder Zugangsdaten zu offenbaren.

Eine hilfreiche Meldung enthält die betroffene Version, eine Beschreibung des Risikos, reproduzierbare Schritte in einer eigenen Testumgebung, erwartetes und beobachtetes Verhalten sowie einen möglichen Lösungsvorschlag. Entferne alle Geheimnisse und personenbezogenen Daten. Teste nicht an fremden Instanzen ohne ausdrückliche Zustimmung.

Wir streben eine koordinierte Prüfung und Behebung an. Es gibt keine zugesicherten Fristen und kein Bug-Bounty-Programm. Bitte stimme die Veröffentlichung technischer Details mit der Projektleitung ab.

## Sichere Nutzung

- Discord-Tokens und Dashboard-Passwörter niemals teilen oder committen. Auch eine mit Windows-DPAPI geschützte `.env` bleibt privat.
- Bei einer möglichen Token-Offenlegung den Bot-Token im Discord Developer Portal sofort zurücksetzen. Weitere betroffene Geheimnisse ebenfalls rotieren und gegebenenfalls aus dem Git-Verlauf entfernen.
- Das Dashboard standardmäßig nur lokal betreiben. Externen Zugriff ausschließlich mit geeigneter Authentifizierung und HTTPS nach [README](README.md) einrichten.
- Dem Bot keine Administratorberechtigung geben. Nur die dokumentierten Kanalberechtigungen erteilen.
- Datenbanken, Backups, Logs und Serverkonfigurationen privat halten. Abhängigkeiten regelmäßig auf Sicherheitsupdates prüfen.

Weitere Hinweise für die Repository-Verwaltung: [Private Schwachstellenmeldungen aktivieren](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository).
