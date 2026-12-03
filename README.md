# RetroPie Touch-Addon

Macht RetroPie komplett per Touchscreen bedienbar, mit dem Display-HAT von
[EduardTele/display_hat_rpi](https://github.com/EduardTele/display_hat_rpi).

Installation und Update mit einem Befehl (als Benutzer `pi`, **ohne** sudo):

```bash
curl -sSL https://raw.githubusercontent.com/Retrust-dot/retropi_touch_addon/main/install.sh | bash
```

Der Befehl erledigt alles:

1. **Display- und Touch-Treiber** installieren bzw. aktualisieren (display_hat_rpi).
   Gespeicherte Treiber-Einstellungen bleiben erhalten.
2. **EmulationStation mit Touch-Bedienung** über RetroPie-Setup aus dem Quellcode bauen.
   Das dauert auf dem Pi 3 etwa 20–40 Minuten. Bei einem Update wird nur neu gebaut, wenn sich
   etwas geändert hat.
3. **WLAN-Fenster** und den **Touch-Dienst für die Textmenüs** einrichten.
4. Am Ende fragt er, ob der Pi neu starten soll.

Getestet für Raspberry Pi 3 mit Raspberry Pi OS **Buster** und RetroPie. Die Paketquellen von
Buster werden dabei automatisch auf das Legacy-Archiv umgestellt.

## Bedienung in EmulationStation

| Geste | Wirkung |
|---|---|
| Finger hoch/runter ziehen | Liste oder Menü folgt dem Finger, schnelles Wischen scrollt mit Schwung weiter |
| Spiel antippen | auswählen (Bild und Infos erscheinen) |
| ausgewähltes Spiel nochmal antippen | Spiel starten |
| **lange drücken** auf ein Spiel | Spieloptionen (Favorit, Metadaten bearbeiten, ...) |
| Menüeintrag antippen | öffnen, Schalter umlegen, Auswahl öffnen |
| Pfeile ◀ ▶ einer Auswahl / Schieberegler | Wert ändern / direkt setzen |
| neben ein Menü tippen | Menü schließen |
| Knopf **‹** oben links | zurück |
| Knopf **☰** oben rechts | Hauptmenü |
| Systemauswahl: links/rechts tippen oder wischen | System wechseln |
| Systemauswahl: Mitte tippen | System öffnen |
| Spielliste: links/rechts wischen | zum vorigen/nächsten System |
| Hilfeleiste unten antippen | die angezeigte Taste (OPTIONS, FAVORITES, ...) |

Texteingaben, z. B. Scraper-Suche, Metadaten oder WLAN-Passwort, öffnen eine **Bildschirmtastatur**.
Sie hat das deutsche QWERTZ-Layout und eine Symbol-Ebene.
Gamepad und Tastatur funktionieren weiterhin ganz normal.

## WLAN

**Hauptmenü → WLAN** oder **RetroPie → WIFI**. Du siehst die Netze in der Umgebung. Netz
antippen, Passwort auf der Bildschirmtastatur eingeben, fertig. Ein verbundenes Netz kann man
dort auch wieder vergessen. Versteckte Netze lassen sich von Hand hinzufügen.

Das WLAN-Land ist auf `DE` eingestellt. Ändern geht in `/etc/retropi-touch.conf` oder bei der
Installation mit `... | WIFI_COUNTRY=AT bash`.

## Textmenüs (RetroPie-Setup, raspi-config, Audio, Bluetooth, ...)

Diese Menüs laufen als Text auf der Konsole. Ein kleiner Dienst (`retropi-touch-console`) macht sie
per Touch bedienbar:

| Geste | Wirkung |
|---|---|
| Zeile antippen | Auswahl springt dorthin |
| markierte Zeile nochmal antippen | bestätigen. In Listen mit Kästchen `[ ]`: an-/abhaken |
| Knopf antippen | `<OK>`, `<Ja>`, `<Auswählen>` ... bestätigen. `<Cancel>`, `<Zurück>`, `<Nein>` ... abbrechen |
| hoch/runter wischen | Liste scrollen |
| links/rechts wischen | zwischen den Knöpfen wechseln |
| lange drücken oder Ecke oben links | zurück (Esc) |

Texteingaben in diesen Menüs brauchen weiterhin eine Tastatur.
Für WLAN gibt es deshalb das eigene Fenster (siehe oben).

## Einstellungen

Die EmulationStation-Einstellungen stehen in
`/opt/retropie/configs/all/emulationstation/es_settings.cfg`. Bearbeite die Datei nur, wenn ES
beendet ist.

| Einstellung | Standard | Bedeutung |
|---|---|---|
| `<bool name="TouchEnabled" value="true" />` | true | Touch-Bedienung an/aus |
| `<bool name="TouchButtons" value="true" />` | true | Knöpfe Zurück/Menü am Bildschirmrand |
| `<bool name="TouchKeyboard" value="true" />` | true | Bildschirmtastatur |
| `<bool name="TouchNativeWifi" value="true" />` | true | RetroPie → WIFI öffnet das Touch-WLAN-Fenster |
| `<int name="TouchLongPressTime" value="600" />` | 600 | ms bis „lange gedrückt“ |
| `<bool name="TouchFlickScroll" value="true" />` | true | Schwung-Scrollen |
| `<bool name="TouchInvertScroll" value="false" />` | false | Scrollrichtung umdrehen |
| `<bool name="TouchInvertSwipe" value="false" />` | false | Wischrichtung links/rechts umdrehen |
| `<int name="TouchSwipeDistance" value="0" />` | 0 (auto) | Mindest-Wischweg links/rechts in Pixeln |

## Installations-Optionen

Optionen setzt du vor `bash`, zum Beispiel `curl -sSL .../install.sh | SKIP_DRIVER=1 bash`.

| Option | Wirkung |
|---|---|
| `SKIP_DRIVER=1` | Display-Treiber nicht anfassen |
| `FORCE_BUILD=1` | EmulationStation auf jeden Fall neu bauen |
| `NO_REBOOT=1` | am Ende nicht nach einem Neustart fragen |
| `WIFI_COUNTRY=XX` | WLAN-Land (Standard `DE`) |

## Deinstallieren

```bash
curl -sSL https://raw.githubusercontent.com/Retrust-dot/retropi_touch_addon/main/uninstall.sh | bash
```

Das entfernt das Addon und installiert wieder das normale EmulationStation. Der Display-Treiber
bleibt dabei installiert.

> Achtung: Wenn du in RetroPie-Setup *Basic install* oder *Update all core packages* ausführst,
> wird ebenfalls das normale EmulationStation installiert. Danach einfach den Installationsbefehl
> oben nochmal ausführen.

## Fehlersuche

- **Touch geht in EmulationStation nicht:** Läuft der Treiber? `systemctl status touch`. Das
  Eingabegerät heißt *Universal-Touch-Pro* (prüfen mit `sudo evtest`).
- **Touch geht in den Textmenüs nicht:** `systemctl status retropi-touch-console` und
  `journalctl -u retropi-touch-console`
- **WLAN-Fenster findet keine Netze:** `sudo /opt/retropi-touch/wifi.sh scan` im Terminal ausführen.
- **Bau fehlgeschlagen:** Das Log liegt in `~/RetroPie-Setup/logs/`.

## Aufbau des Repos

```
install.sh / uninstall.sh                     Ein-Befehl-Installation / Entfernen
retropie/scriptmodules/supplementary/
  emulationstation-touch.sh                   RetroPie-Setup-Modul (baut ES)
  emulationstation-touch/01-touch.diff        Touch-Patch für EmulationStation (Stand v2.12.0, a31c36a)
files/wifi.sh                                 WLAN-Hilfe (wpa_supplicant oder NetworkManager)
files/touch-console.py                        Touch-Dienst für dialog/whiptail-Menüs
files/retropi-touch-console.service           systemd-Dienst dazu
```

## Danke

- Display- und Touch-Treiber: [EduardTele/display_hat_rpi](https://github.com/EduardTele/display_hat_rpi)
- [RetroPie](https://retropie.org.uk/) und [RetroPie EmulationStation](https://github.com/RetroPie/EmulationStation) (MIT-Lizenz)
