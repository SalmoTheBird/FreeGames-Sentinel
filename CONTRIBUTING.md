# Zu FreeGames Sentinel beitragen

Danke für dein Interesse! Beiträge zu Fehlerbehebungen, Datenquellen, Tests, Übersetzungen und Dokumentation sind willkommen. Zuverlässigkeit und verifizierte Gratis-Angebote haben Vorrang vor der Anzahl unterstützter Plattformen.

## Einstieg

Voraussetzungen: Git und Python 3.12 oder neuer. Erstelle auf GitHub einen Fork, klone deinen Fork und öffne dessen Hauptordner im Terminal.

Unter Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
```

Unter Linux/macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
```

Für die automatisierten Tests ist kein Discord-Token erforderlich. Sie verwenden synthetische Daten und Transportattrappen. Für manuelle Tests verwende einen separaten Discord-Testserver und ein eigenes Datenverzeichnis (`DATA_DIR`); teste nie gegen fremde oder produktive Server ohne Erlaubnis. Weitere Details: [README](README.md), [Quickstart](QUICKSTART.md).

## Änderungen einreichen

1. Prüfe, ob es bereits ein passendes Issue oder einen Pull Request gibt.
2. Lege einen Branch an, z. B. `git switch -c fix/epic-parser`.
3. Halte die Änderung klein und fachlich zusammenhängend. Ergänze Tests für neue Funktionen und Fehlerkorrekturen.
4. Führe die Tests lokal aus. Aktualisiere bei Bedarf README, PROVIDERS oder den Changelog unter `Unreleased`.
5. Prüfe den Diff auf Zugangsdaten, personenbezogene Informationen, fremden Code und versehentlich enthaltene Laufzeitdateien.
6. Pushe deinen Branch in deinen Fork und eröffne einen Pull Request gegen den Standardbranch. Beschreibe Motivation, Änderung, Testresultate und bekannte Einschränkungen.

## Technische Standards

- Verwende den bestehenden asynchronen Aufbau, Typannotationen, überschaubare Funktionen und aussagekräftige Fehlerbehandlung. Blockiere den Event-Loop nicht.
- Bewahre die Trennung von Provider, Verifikation, Datenbank, Discord-Auslieferung und Dashboard.
- Verwende UTC intern, korrekte IANA-Zeitzonen sowie Preise in kleinsten Währungseinheiten. Erfinde keine Preise, Fristen oder Angebotsdaten.
- Behalte Kanalberechtigungen, kontrollierte Erwähnungen, sichere Standardwerte und datensparsame Logs bei.
- Schreibe reproduzierbare Tests ohne echte Discord-Nachrichten oder unnötige Live-Abfragen.
- Prüfe bei neuen Abhängigkeiten Herkunft, Lizenz, Kompatibilität und Notwendigkeit.

### Neue oder geänderte Provider

Lies zuerst [PROVIDERS.md](PROVIDERS.md). Implementiere die vorhandene Provider-Schnittstelle in `sentinel/providers/`, registriere die Quelle, aktualisiere die zulässigen Store-Domains bei Bedarf und dokumentiere die Abdeckung. Respektiere Nutzungsbedingungen, Abfrageintervalle und Rate Limits. Prüfe Nullpreis, Region, Währung, Edition, Angebotstyp, Ablauf und Fehlerfälle. Ein Quellenausfall ist kein Ablaufnachweis. Ein ungeprüfter Hinweis ist kein bestätigtes Gratis-Angebot.

## Sicherheit und Zusammenarbeit

Veröffentliche keine `.env`, Tokens, Datenbanken, Backups oder unbereinigten Logs. Melde Sicherheitsprobleme ausschließlich gemäß [SECURITY.md](SECURITY.md). Beachte den [Verhaltenskodex](CODE_OF_CONDUCT.md). Reiche nur Beiträge ein, für die du die erforderlichen Rechte besitzt und die unter der Projektlizenz veröffentlicht werden dürfen; behalte bestehende Drittanbieterhinweise bei.
