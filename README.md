# FreeGames Sentinel

**Version 1.0.0 · OVERWATCH**

FreeGames Sentinel prüft öffentliche Store-Daten und veröffentlicht bestätigte Gratis-Angebote in Discord. Das lokale Dashboard zeigt Angebote, Quellengesundheit, Servereinstellungen, Statistiken und Protokolle. Der Scanner benötigt keinen kostenpflichtigen Dienst und kann auch ohne Discord-Token mit dem Dashboard betrieben werden.

## Installation unter Windows

1. Installiere Python 3.12 oder neuer und entpacke das Projekt an einen dauerhaften Ort mit Schreibzugriff. Entwickelt und getestet wurde es mit Windows und Python 3.12.10. [Python für Windows](https://www.python.org/downloads/windows/)
2. Starte `Install.bat`. Das Skript erstellt `.venv`, installiert die festgelegten Python-Bibliotheken, prüft wichtige Imports und initialisiert SQLite. Die Installation benötigt für den Paketdownload Internetzugriff.
3. Richte eine Discord-Anwendung wie unten beschrieben ein. `Setup.bat` prüft den Token bei Discord, speichert ihn unter Windows mit DPAPI für dein Windows-Konto und gibt den Einladungslink aus.
4. Starte `Start.bat`. Das Konsolenfenster zeigt den Prozess und die Diagnosen. Öffne `Dashboard.bat` für das Dashboard unter `http://127.0.0.1:8765/`. Beende den Prozess mit `Stop.bat` oder Strg+C. Das Datenverzeichnis lässt genau eine laufende Instanz zu.

Ein kurzer Einstieg steht in [QUICKSTART.md](QUICKSTART.md). Für den Betrieb ohne Bot-Token eignen sich `Start.bat --no-discord` oder `python main.py run --no-discord`.

## Einrichtung in Discord

1. Öffne **New Application** und gib der Anwendung den Namen **FreeGames Sentinel**. Öffne **Bot** und nutze **Reset Token**. Gib den Token ausschließlich in die verdeckte Eingabe von `Setup.bat` ein oder injiziere ihn über eine sichere Prozessumgebung. Behandle ihn wie ein Passwort. Bei Offenlegung musst du ihn im Developer Portal zurücksetzen. [Discord Developer Portal](https://discord.com/developers/applications)
2. Aktiviere **Guild Install**. Die Installation verwendet die Scopes `bot` und `applications.commands`. Die Anwendung registriert ihre Slash-Befehle über das Gateway. Das **Interactions Endpoint URL**-Feld bleibt leer. Die privilegierten Intents für Mitglieder, Nachrichteninhalt und Präsenzen können ausgeschaltet bleiben. [Installation und Scopes](https://github.com/discord/discord-api-docs/blob/main/developers/quick-start/getting-started.mdx)
3. Öffne den Einladungslink von `Setup.bat`. Verwende im Zielkanal die Berechtigungen **Kanal anzeigen**, **Nachrichten senden**, **Links einbetten** und **Nachrichtenverlauf anzeigen**. Der Verlauf wird beim Abgleich eines Versandstatus benötigt. Der Bot arbeitet ohne Administratorberechtigung. Bei einer optionalen Ping-Rolle muss diese erwähnbar sein oder der Bot im Kanal die passende Berechtigung haben. `@everyone` und `@here` sind gesperrt. [Discord-Berechtigungen](https://github.com/discord/discord-api-docs/blob/main/developers/platform/oauth2-and-permissions.mdx)
4. Lege `#gratis-games` als Textkanal an und starte `/setup` mit **Server verwalten**. Wähle Sprache, Land, Währung, IANA-Zeitzone, Kanal, Plattformen, Angebotstypen, Rolle, Erinnerungen und Nachrichtendesign. Sende die gekennzeichnete Testnachricht und speichere. Mit `/setchannel kanal:#gratis-games` kannst du den Kanal später ändern.

Die Befehle werden global registriert. Für die Entwicklung setzt `DISCORD_GUILD_ID` die Registrierung auf einen einzelnen Testserver. `/status` unterscheidet den Gateway-Status vom Zustand der Stores. Bei gescheiterter Befehlsregistrierung erscheint ein entsprechender Hinweis in den Diagnoseinformationen. [Discord Application Commands](https://github.com/discord/discord-api-docs/blob/main/developers/interactions/application-commands.mdx)

### Befehle

| Bereich | Befehle |
|---|---|
| Aktuelle Angebote und Archiv | `/free`, `/steam`, `/epic`, `/gog`, `/upcoming`, `/ending`, `/search spielname:`, `/history` |
| Information | `/stats`, `/help`, `/about` |
| Einrichtung mit „Server verwalten“ | `/setup`, `/settings`, `/setchannel`, `/setrole`, `/platforms`, `/filters`, `/language` |
| Prüfung mit „Server verwalten“ | `/test`, `/scan`, `/status`, `/diagnostics`, `/blacklist list`, `/blacklist add`, `/blacklist remove` |

Die Laufzeittexte gibt es auf Deutsch und Englisch. Die Namen und Beschreibungen im Discord-Befehlsverzeichnis bleiben deutsch. Store-Buttons öffnen den veröffentlichten Store-Eintrag. Der Bot tätigt keine Käufe und beansprucht keine Angebote. Persönliche Erinnerungen kommen per Direktnachricht und benötigen dafür die entsprechende Einstellung des Discord-Nutzers.

## Angebote und Datenquellen

| Plattform | Abdeckung |
|---|---|
| Steam | Gratis-zum-Behalten-Aktionen, kostenlose Spielwochenenden und ein begrenzter permanenter Gratis-Katalog. Enthält auch Gratis-DLCs, Demos und Trials, sofern der Store sie kennzeichnet. |
| Epic Games Store | Regionale Gratisaktionen und kommende Angebote aus dem öffentlichen Store-Feed. Unaufgelöste Mystery-Platzhalter werden übersprungen. |
| GOG | Regionaler 100-Prozent-Rabatt im öffentlichen Katalog und ein begrenzter permanenter Gratis-Katalog. Exklusive Startseitenaktionen ohne Katalogpreis liegen außerhalb der Abdeckung. |
| itch.io | Ein Ausschnitt offizieller Gratisaktionen und bestätigter Preise in **USD**. Plattform aktivieren und im Profil USD wählen. Das EUR-Profil zeigt keine USD-Originalpreise. |
| Andere Plattformen | Ubisoft Connect, EA app, Microsoft Store, Xbox, PlayStation, Nintendo eShop, Fanatical, Humble und Prime Gaming stehen in 1.0.0 als nicht verfügbar in der Quellenübersicht. |

GamerPower ist eine unabhängige Bestätigung für Angebote, die sich eindeutig einem offiziellen Store-Eintrag zuordnen lassen. Die Validierung prüft Region, Währung, Nullpreis, Angebotstyp, bekannte Zeitgrenzen und Store-Domains. Widersprechende aktuelle offizielle Preise halten die betroffene Veröffentlichung zurück. Die Vertrauensbewertung beschreibt die vorliegenden Quellenbelege. Vollständige Quellenlinks, Intervalle und Abdeckungsgrenzen stehen in [PROVIDERS.md](PROVIDERS.md). [GamerPower](https://www.gamerpower.com/)

Standardmäßig veröffentlicht der Bot Angebote zum dauerhaften Behalten, Free Weekends und Giveaways. Angekündigte Angebote dieser Typen können bis zu sieben Tage vorher erscheinen. DLC, Demo, Trial, Free-to-Play und Abonnement-Belohnungen sind einzeln aktivierbar, soweit die Quelle genug Daten für die jeweilige Kategorie liefert. DLCs sind bei Ersteinrichtung ausgeschaltet, damit der bestehende Gratiskatalog keinen Stapel Meldungen auslöst. Die 24-Stunden- und Ein-Stunden-Hinweise und die wöchentliche Zusammenfassung sind optional. Die Zusammenfassung wird montags ab 09:00 Uhr Server-Ortszeit eingeplant.

Der Scanner erhält standardmäßig alle fünf Minuten Gelegenheit zu prüfen. Er hält pro Quelle die längere Mindestwartezeit sowie angegebene Rate Limits ein. Das gilt auch für `/scan`. Angebote mit angegebenem Endzeitpunkt werden zu diesem Zeitpunkt als abgelaufen behandelt. Bei undatierten Giveaways verschwindet ein Eintrag nach 30 Minuten ohne erneute Bestätigung aus der aktiven Ansicht. Katalogbeobachtungen ohne Aktionstermin erhalten keinen künstlichen Ablaufzeitpunkt. Für ein undatiertes Giveaway mit derselben Store-ID kann der Bot eine spätere Neuauflage nicht eindeutig vom ersten Durchlauf unterscheiden.

Eine neue Quelle implementiert `name`, `platforms`, `min_interval` und `async fetch(region, currency)` in `sentinel/providers/`. Verwende `Candidate`, den bestehenden HTTP-Client und die kanonische Produkt- oder Editions-ID. Ergänze die Quellenliste, dokumentiere verifizierte Antworten und Lesezugriff, pflege die Store-Domain in `sentinel/core/verification.py` und sichere Parser und Preislogik mit anonymisierten Fixtures ab.

## Dashboard

| Seite | Inhalt |
|---|---|
| Übersicht | Verbindungszustand, Systemzustand, Laufzeit, Angebote, geschätzte Ersparnis und nächste Scanner-Runde |
| Live-Feed | Kacheln mit Store-Covern, Suche, Plattform- und Typfilter, Countdown und Store-Link |
| Datenquellen | Quellengesundheit, Antwortzeit, letzte erfolgreiche Prüfung, Treffer und Fehler |
| Server-Einstellungen | Kanäle, Rollen, Filter, Sprache, Region und weitere gespeicherte Discord-Einstellungen |
| Analysen | Plattformen, Zeitreihen, geschätzte Ersparnis und Scan-Ergebnisse |
| Systemprotokoll | Regelmäßig aktualisierte Einträge, Suche und Filter |

Das Dashboard bindet ausschließlich an `127.0.0.1`. Es ist standardmäßig ohne Passwort für Benutzer desselben Rechners verfügbar. Servereinstellungen lassen sich auf einem vertrauenswürdigen Rechner verwalten. Verwende Discord-IDs von tatsächlichen Textkanälen und Rollen desselben Servers. Die Versandprüfung prüft diese Zuordnung und Berechtigungen noch einmal. Die Ersparnis ist eine Summe gemeldeter Originalpreise für Angebote zum Behalten und Giveaways im ausgewählten Markt. Sie erfasst keine tatsächlich eingelösten Spiele. Die Zeitreihen verwenden UTC.

Für einen einzelnen Fernzugriff kannst du den lokalen Port per SSH weiterleiten, beispielsweise mit `ssh -N -L 8765:127.0.0.1:8765 benutzer@server`. Bei einem HTTPS-Reverse-Proxy setze `DASHBOARD_PUBLIC_URL` auf die exakte öffentliche HTTPS-Origin und `DASHBOARD_TOKEN` auf mindestens 32 URL-sichere Zeichen. Erzeuge ein zufälliges Geheimnis zum Beispiel mit `python -c "import secrets; print(secrets.token_urlsafe(36))"`. Der Benutzername lautet `sentinel`, das Passwort ist der Dashboard-Token. Die Authentifizierung schützt in diesem Modus auch den lokalen Zugang.

Der Reverse-Proxy muss auf demselben Host laufen, den öffentlichen Host-Header erhalten und `X-Forwarded-Proto` selbst setzen. Beispiel für Caddy mit einer DNS-Adresse, die auf den Server zeigt:

```caddyfile
sentinel.example.org {
    reverse_proxy 127.0.0.1:8765
}
```

In diesem Beispiel ist `DASHBOARD_PUBLIC_URL=https://sentinel.example.org`. Halte den Uvicorn-Port auf Loopback. Das Dashboard prüft Host, HTTPS, Zugangsdaten und bei Änderungen die Origin. [Caddy Reverse Proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

## Betrieb auf Linux, Raspberry Pi oder VPS

Python 3.12 oder neuer und eine aktive Internetverbindung sind Voraussetzung. Installiere unter einem eigenen Dienstkonto, das Schreibzugriff auf das Datenverzeichnis besitzt. Beispiel für den manuellen Start:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py init
.venv/bin/python main.py setup
.venv/bin/python main.py run
```

Auf Linux speichert `setup` den Token in der lokalen `.env` mit Modus 0600. Setze für einen Systemdienst die Werte in der geschützten Environment-Datei oder injiziere sie über deine Hosting-Umgebung. Ein gesetzter `DISCORD_TOKEN` aus der Prozessumgebung hat Vorrang. Ein mit Windows-DPAPI geschützter Token kann nur mit dem ursprünglichen Windows-Konto entschlüsselt werden. Ein neuer Host oder ein anderes Konto braucht eine erneute Einrichtung.

- **Windows-Autostart:** Lege in der Aufgabenplanung einen Trigger **Beim Start** oder **Bei Anmeldung** an. Aktion ist `cmd.exe` mit `/c Start.bat`, als Startverzeichnis der Projektordner. Wähle das gleiche Benutzerkonto wie bei `Setup.bat` und aktiviere die Ausführung unabhängig von der Anmeldung, wenn der PC früh starten soll. Konfiguriere für den unbeaufsichtigten Aufruf `SENTINEL_UNATTENDED=1` in der Umgebung des Prozesses oder nutze direkt `.venv\Scripts\python.exe main.py run`.
- **systemd:** Lege ein Dienstkonto `sentinel` an und passe die Pfade in [scripts/freegames-sentinel.service](scripts/freegames-sentinel.service) an. Kopiere die Unit nach `/etc/systemd/system/` und lege `/etc/freegames-sentinel.env` mit Datei-Modus 0600 und dem Token an. Dann `sudo systemctl daemon-reload` und `sudo systemctl enable --now freegames-sentinel`. Logs beobachtest du mit `journalctl -u freegames-sentinel -f`.
- **Docker:** Setze `DISCORD_TOKEN` sicher in der Shell-Umgebung oder einer lokalen Compose-Env-Datei. Starte mit `docker compose up -d --build` und prüfe mit `docker compose logs -f sentinel`. Das benannte Volume hält SQLite und Backups. Das Standard-Compose-Profil betreibt den Bot ohne Dashboard-Port. Für ein Dashboard im Docker-Dienst auf einem Linux-Host kannst du `network_mode: host` und `DASHBOARD_ENABLED: "true"` ergänzen. Der Server bleibt damit an Host-Loopback gebunden und kann über SSH oder den beschriebenen HTTPS-Proxy erreicht werden. [Docker Host Networking](https://docs.docker.com/engine/network/drivers/host/)

Bei lokaler Ausführung muss der PC eingeschaltet und mit dem Internet verbunden bleiben. Ein Autostart startet die Anwendung nach einem Neustart, sofern der Host selbst läuft.

## Wiederherstellung und Diagnose

Alle Zeitangaben in der Datenbank werden in UTC verarbeitet. Einstellungen, Angebote, Scanresultate, Erinnerungen und Versandvorgänge bleiben über Neustarts erhalten. SQLite verwendet WAL und transaktionale Migrationen. Eine konsistente SQLite-Sicherung wird beim Start und dann täglich angelegt. Die letzten 14 Sicherungen bleiben erhalten. Systemprotokolle der letzten 30 Tage stehen im Dashboard.

Stoppe die laufende Instanz vor manuellen Sicherungs- und Wiederherstellungskommandos. Verwende unter Windows `.venv\Scripts\python.exe` anstelle von `python`, falls die Umgebung im Terminal nicht aktiviert ist.

```text
python main.py status
python main.py status --health
python main.py backup
python main.py restore data/backups/sentinel-<Zeitstempel>.sqlite3
python main.py retry-failed
```

Der Restore prüft die Sicherung und legt vorher eine Sicherung der vorhandenen Datenbank an. Eine ältere Sicherung kann Meldungen nicht kennen, die erst nach dem Sicherungszeitpunkt veröffentlicht wurden. Verwende zum Fortsetzen des normalen Betriebs die neueste konsistente Sicherung.

Ein eindeutiger Datenbankschlüssel verhindert die erneute Planung derselben Benachrichtigung. Beim Versand dient eine Discord-Nonce der Deduplizierung in einem kurzen Zeitfenster. Falls der Prozess während eines nicht eindeutig bestätigten Versands endet, sucht er nach der Vorgangsmarkierung im Discord-Verlauf. Bleibt der Ausgang nach Ablauf des Deduplizierungsfensters unklar, zeigt die Diagnose den Prüfbedarf und unterdrückt eine automatische zweite Nachricht. `retry-failed` nimmt nur Vorgänge mit eindeutigem Fehlschlag nach Behebung der Ursache wieder auf.

| Beobachtung | Prüfung |
|---|---|
| Bot online, keine Meldungen | `/status` für Quelle und Funktion, `/settings` für Kanal, Region, Währung und Filter. `/test` prüft die aktuellen Kanalberechtigungen. |
| Slash-Befehle fehlen | Prüfe App-Installation und Bot-Status. Bei gesetzter `DISCORD_GUILD_ID` erscheint die Registrierung im ausgewählten Testserver. |
| Benachrichtigung wurde verweigert | Prüfe Kanalberechtigungen, Rollen und Verlauf. Danach kannst du bekannte Fehlschläge mit `retry-failed` erneut einreihen. |
| Einzelne Quelle in Störung | Quellenstatus und letztes erfolgreiches Ergebnis ansehen. Die übrigen Quellen laufen weiter. Der Scanner beachtet Retry-After und exponentielle Wartezeit. |
| Dashboard lädt nicht | `status`, Start-Konsole, `DASHBOARD_ENABLED` und `DASHBOARD_PORT` prüfen. Bei externem Zugriff auch Proxy, Host und HTTPS prüfen. |

## Entwicklung und Tests

```text
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q
```

Die Tests verwenden synthetische Antworten in temporären Datenbanken und Discord-Transportattrappen. Sie veröffentlichen keine Spiele. `python main.py scan` führt bei gestoppter Instanz einen echten Store-Scan ohne Discord-Auslieferung aus. Ein separates Testdatenverzeichnis lässt sich per `DATA_DIR` setzen.
