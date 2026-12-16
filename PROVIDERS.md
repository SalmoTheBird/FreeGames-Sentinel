# Quellen und Prüftiefe

Stand der Live-Abfrage ist der 16. Dezember 2026. Abfragen sind öffentlich, lesend und erfordern keinen kostenpflichtigen Schlüssel. Die Tabelle nennt Mindestabstände pro Markt. Die konfigurierte globale Scanperiode kann die Abstände erhöhen.

| Plattform | Quellenkennung und Mindestabstand | Auswertung |
| --- | --- | --- |
| Epic Games Store | `epic_store`, 5 Minuten | Der regionale Store-Feed liefert aktuelle Aktionen und namentlich angekündigte Aktionen mit Preis und Start- und Endzeit. Enthüllte Vault-Spiele werden mit ihrem Store-Inhalt und der richtigen Edition abgeglichen. Der Feed des Stores ist öffentlich erreichbar, sein Schema kann sich ändern. [Offizielle Aktionsseite](https://store.epicgames.com/free-games) · [Regionaler Feed für Österreich](https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=en-US&country=AT&allowCountries=AT) |
| Steam | `steam_store`, 5 Minuten · `steam_weekends`, 15 Minuten · `steam_free_catalog`, 30 Minuten | Die Suche und die Aktionsseite liefern App-IDs. StoreBrowse bestätigt Region, Produkttyp, Gratislizenz, Ablaufzeit und verfügbare Metadaten. Temporäre Gratis-Spielzeit wird separat ausgewertet. Die reguläre Gratis-Suche betrachtet einen begrenzten Ausschnitt neuer Veröffentlichungen. [Steam-Angebote](https://store.steampowered.com/specials/) · [Valve-Dokumentation zu Free Weekends](https://partner.steamgames.com/doc/marketing/discounts/freeweekends) |
| GOG | `gog_catalog`, 10 Minuten · `gog_free_catalog`, 30 Minuten | Der regional nach Preis sortierte Katalog liefert aktuell verifizierte Nullpreise. Aktionen brauchen einen vorherigen Preis und 100 % Rabatt. Dauerhaft kostenlose Produkte werden separat erfasst. Eine Aktion ohne Store-Endzeit wird nach 30 Minuten ohne erneute erfolgreiche Preisbestätigung aus der aktiven Ansicht ausgeblendet. Exklusive Giveaways auf der Startseite ohne passenden Katalogpreis liegen außerhalb der Abdeckung. [GOG-Katalog](https://www.gog.com/en/games) · [GOG-Produktdaten für Partner](https://support.gog.com/hc/en-us/articles/4405004689297-How-to-join-the-GOG-Affiliate-Program) |
| itch.io | `itch_store`, 15 Minuten | Der dokumentierte RSS-Feed und exakte Hinweise von GamerPower identifizieren Aktionen. Die itch.io-Produktseite muss 100 % Rabatt, USD 0,00 und das Ablaufdatum bestätigen. Die Plattform muss aktiviert sein und das Serverprofil muss USD verwenden, weil diese Beträge im Store in USD ausgezeichnet werden. [Offizielle RSS-Dokumentation](https://itch.io/docs/api/overview) · [RSS-Aktionsfeed](https://itch.io/games/on-sale.xml) |
| Unabhängige Bestätigung | `gamerpower`, 15 Minuten, gemeinsame Feed-Daten bis 10 Minuten im Speicher | Der Dienst meldet Giveaways. Für den Abgleich zählen nur Weiterleitungsziele mit einer exakten, unterstützten Store-Identität. Der Store-Adapter liefert die regionale Bestätigung. [Daten von GamerPower](https://www.gamerpower.com/) · [API, Nutzungsbedingungen und Abruflimit](https://www.gamerpower.com/api-read) |

Ubisoft Connect, EA App, Microsoft Store, Xbox, PlayStation Store, Nintendo eShop, Fanatical, Humble Bundle und Prime Gaming stehen in der Registry als **nicht verfügbar**. Für diese Plattformen wird in Version 1.0.0 kein Angebot veröffentlicht. Das Modell unterstützt Abonnementangebote, die integrierten Quellen liefern dafür zurzeit keine verifizierten Einträge.

Der Katalogumfang hängt vom jeweiligen Store-Feed ab. Steam- und GOG-Katalogabfragen lesen pro Scan jeweils eine begrenzte Trefferseite. Bei Epic können Mystery-Aktionen nach der Enthüllung sichtbar werden und der Originalpreis kann fehlen. Eine Ablauffrist erscheint nur, wenn die Quelle sie eindeutig liefert. Ein fehlgeschlagener Abruf dient nicht als Nachweis, dass eine Aktion abgelaufen ist.

## Windows-Live-Test, Österreich

- Alle acht Adapteraufrufe liefen mit Python 3.12 und aiohttp erfolgreich. Die Primärquellen lieferten jeweils HTTP 200 für die verwendeten Endpunkte.
- Epic bestätigte eine dauerhafte Gratis-Aktion. GamerPower bestätigte dieselbe Store-Edition. Der Store lieferte das Ablaufdatum und keinen belastbaren Normalpreis.
- Steam bestätigte zwei Gratis-DLC-Aktionen und zwei zeitlich begrenzte Free Weekends. Ein DLC wurde unabhängig bestätigt. Die separate Gratis-Suche lieferte 24 Datensätze.
- GOG lieferte 48 Einträge im regulären Gratis-Katalog. Die Rabattabfrage lief erfolgreich und ergab bei diesem Abruf keine qualifizierende Gratis-Aktion.
- itch.io lieferte zwölf anhand der jeweiligen Produktseite geprüfte USD-Aktionen. Der serverseitige Währungsfilter wird zusätzlich zur Angebotsprüfung angewandt.
- `tests/test_providers.py` prüft die Parser mit ausschließlich synthetischen Testdaten, darunter positive und negative Preisfälle, regionale Blockierungen, Editionsidentitäten, Quellenfehler und HTTP 429.

## Neue Anbieter

Implementiere `Provider` aus `sentinel/providers/base.py` und registriere die Plattform sowie die Instanz in `sentinel/providers/__init__.py`. Hinterlege fachlich passende Store-Domains in `sentinel/core/verification.py`. Nutze kanonische Produkt- oder Editionskennungen, UTC-Zeitangaben, die tatsächliche Währung und Preise in kleinsten Währungseinheiten. Ein Fehler im Antwortschema sollte als `ProviderError` sichtbar werden. Für Kalender, Abonnements und Gratislizenzen zählen konkrete Angaben der Quelle. Tests gehören in das Testverzeichnis und dürfen den Adapterbetrieb nicht mit Beispieldaten versorgen.
