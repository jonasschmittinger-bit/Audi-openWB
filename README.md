# Audi-openWB

Ein Raspberry Pi liest den **Ladestand (SoC)** und die **elektrische Restreichweite** aus myAudi. Die openWB ruft beide Werte im Heimnetz über ihr HTTP-SoC-Modul ab. Der Pi speichert die letzte Messung im Arbeitsspeicher. Eine Abfrage der Wallbox löst dadurch keinen zusätzlichen Aufruf bei Audi aus.

Die Brücke ist ein unabhängiges Community-Projekt. Sie verwendet einen inoffiziellen Audi-Connector für CarConnectivity. Änderungen bei Audi können den Zugriff unterbrechen. Ein VW-EU-Data-Act-Datenpaket und ein MQTT-Broker sind für diesen Weg nicht erforderlich.

## Voraussetzungen

- Raspberry Pi mit Debian oder Raspberry Pi OS, Python 3.11 bis 3.13, systemd und Internetzugang
- Eigenes myAudi-Konto, in dem das Fahrzeug aktuelle Ladedaten meldet
- openWB mit **HTTP SOC Module** und Zugriff auf den Pi im lokalen Netz
- Feste private IPv4-Adressen für beide Geräte, z. B. per DHCP-Reservierung im Router

> Nutze die Brücke ausschließlich im vertrauenswürdigen Heimnetz. Sie erlaubt Abfragen von den eingetragenen IP-Adressen des Pi und der Wallbox. HTTP ist unverschlüsselt. Eine IP-Prüfung ersetzt keine sichere Anmeldung. Öffne den Port nicht zum Internet.

## Installation

Lade `Audi-openWB.zip` unter **Releases** herunter und kopiere sie ins Home-Verzeichnis des Pi. Nutze ein normales Benutzerkonto per SSH. Wenn du das Repository bereits geklont hast, entfällt das Entpacken.

```bash
sudo apt update
sudo apt install -y python3-venv git unzip curl
cd ~
unzip Audi-openWB.zip
cd Audi-openWB
bash einrichten.sh
```

1. Gib die IPv4-Adresse des Pi und danach die der openWB ein. Die Standardwerte sind Port `8787`, ein Abruf alle fünf Minuten und ein maximales Messwertalter von 30 Minuten.
2. Öffne den angezeigten Anmeldelink in einem privaten Browserfenster auf deinem eigenen Rechner. Prüfe die Adresse des VW-Anmeldedienstes `group.identity.vwgroup.io` und melde dich mit deinem Konto an.
3. Der Browser leitet auf `localhost:8080/myaudi-callback` zurück. Bei freiem Port ist ein Verbindungsfehler zu erwarten. Füge die **vollständige Rückleitungsadresse** ausschließlich in die wartende Eingabe deines eigenen Terminals ein. Die Eingabe bleibt unsichtbar. Ignoriere die optionalen MQTT-Hinweise des Login-Helfers.
4. Wähle dein Fahrzeug anhand der letzten vier Stellen der FIN. Die Einrichtung bricht bei mehrdeutigen Endungen ab. Danach zeigt sie die drei lokalen URLs an.
5. Für den Betrieb ohne aktive Anmeldung wähle beim Autostart `j`. Diese Option aktiviert über `loginctl enable-linger` auch andere aktivierte Benutzerdienste dieses Linux-Kontos nach einem Neustart.

## openWB konfigurieren

Öffne **Konfiguration → Fahrzeuge**, wähle das passende Fahrzeug und übernimm die URLs aus dem Terminal. Im folgenden Beispiel stehen `PI-IP` und `PORT` für die bei der Einrichtung gewählten Werte.

| Einstellung | Empfehlung |
| --- | --- |
| SoC-Modul des Fahrzeugs | HTTP SOC Module |
| SoC URL | `http://PI-IP:PORT/soc` |
| Reichweiten URL | `http://PI-IP:PORT/range` (optional) |
| SoC direkt aus Fahrzeug auslesen | Nein |
| SoC während der Ladung berechnen | Nein |
| Während der Ladung | 5 Minuten |
| Ohne laufende Ladung | 15 Minuten |

Speichere die Einstellungen und wähle das Fahrzeug am Ladepunkt aus. Prüfe unter **Status → Fahrzeug** beide Werte. Manche Ansichten zeigen nur den Ladestand. Falls der Audi keine Reichweite liefert, lass die Reichweiten-URL leer.

## Werte prüfen

| Pfad | Antwort |
| --- | --- |
| `/soc` | Ganzzahl von 0 bis 100 in Prozent |
| `/range` | Elektrische Restreichweite in ganzen Kilometern |
| `/status` | Letzte bekannte Werte einschließlich Messzeitpunkten, auch wenn sie veraltet sind |

Auf dem Pi kannst du jede ausgegebene URL mit `curl -i` prüfen. Nutze dabei die konfigurierte IP-Adresse des Pi. Die Schnittstelle lauscht ausschließlich dort.

- **HTTP 403** bedeutet, dass die anfragende IP-Adresse nicht zugelassen ist.
- **HTTP 503** bedeutet, dass der angeforderte Wert fehlt, zu alt ist oder sein Zeitstempel zu weit in der Zukunft liegt. Nach mehr als drei Abfrageintervallen ohne erfolgreichen Abruf sperrt die Brücke die Zahlen ebenfalls.
- Ein abgestelltes Fahrzeug kann längere Zeit keine neuen Daten melden. Lege ein verbindliches Ladelimit direkt im Fahrzeug fest.

## Betrieb und Datenschutz

```bash
systemctl --user status audi-openwb.service
journalctl --user -u audi-openwb.service -n 20 --no-pager
```

Für eine neue Anmeldung oder geänderte IP-Adressen stoppe den Dienst und starte im Projektordner erneut `bash einrichten.sh`. Weitere Hinweise stehen in der [Anleitung](ANLEITUNG.txt).

```bash
systemctl --user stop audi-openwb.service
bash einrichten.sh
```

Die Installation liegt unter `~/.local/share/audi-openwb/`. Der private Ordner enthält die virtuelle Python-Umgebung, den Connector, das Zugangstoken, die Sitzung und die Konfiguration. Die Konfiguration enthält einen SHA-256-Prüfwert der FIN. Die Brücke stellt über HTTP keine Dateien bereit.

**Halte Anmeldelinks, Rückleitungsadressen, Token und Sitzungsdateien geheim.** Entferne personenbezogene Daten aus Fehlerberichten. Veröffentliche niemals den Installationsordner oder dessen Sicherung. Die mitgelieferte `.gitignore` lässt nur die sechs vorgesehenen Projektdateien zu. Sie kann sensible Angaben innerhalb dieser Dateien nicht erkennen.

## Abhängigkeiten und Lizenz

Die Einrichtung installiert [CarConnectivity 0.11.11](https://pypi.org/project/carconnectivity/0.11.11/) und [CarConnectivity-connector-audi, Stand 828f576](https://github.com/foobar26/CarConnectivity-connector-audi/tree/828f576cdf22c18126d65721c43d115e226a3254) in einer eigenen Python-Umgebung. Der Connector stellt den Anmeldehelfer bereit.

Für den Quelltext in diesem Repository gilt die [MIT-Lizenz](LICENSE). Die externen Projekte behalten ihre jeweiligen Lizenzen. Dies ist keine offizielle Software von Audi, Volkswagen oder openWB.
