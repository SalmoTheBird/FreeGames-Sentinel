# FreeGames Sentinel 1.0.0

## In fünf Schritten unter Windows

1. Entpacke die ZIP vollständig und installiere [Python 3.12](https://www.python.org/downloads/windows/). Öffne `Install.bat`. Falls die Ausgabe beim Doppelklick zu schnell schließt, starte die Datei in einem geöffneten Terminal.
2. Erstelle im [Discord Developer Portal](https://discord.com/developers/applications) eine Anwendung. Öffne **Bot** und verwende **Reset Token**, um den Bot-Token anzuzeigen. Die drei privilegierten Gateway Intents können ausgeschaltet bleiben.
3. Öffne `Setup.bat`, füge den Token in die verdeckte Eingabe ein und bestätige mit Enter. Öffne anschließend den ausgegebenen Einladungslink, wähle deinen Server und bestätige die angeforderten Kanalberechtigungen.
4. Öffne `Start.bat`. Lege in Discord einen Textkanal namens `#gratis-games` an. Führe dort `/setup` aus, wähle den Kanal, sende die Testnachricht und speichere die Einstellungen. Für die Steuerbefehle brauchst du in Discord **Server verwalten**.
5. Öffne `Dashboard.bat` oder rufe [das lokale Dashboard](http://127.0.0.1:8765/) im Browser auf. `/status` zeigt den Zustand der Quellen, `/free` die verfügbaren Angebote und `Stop.bat` beendet den laufenden Prozess.

Österreich, EUR und `Europe/Vienna` sind voreingestellt. Der Bot kann auf einem anderen Gerät dauerhaft laufen. Bei lokaler Ausführung muss der PC eingeschaltet und mit dem Internet verbunden sein.

Die Einrichtung, alle Befehle und die Möglichkeiten zur Fehlerbehebung findest du in [README.md](README.md).
