#!/bin/bash
# retropi_touch_addon - Touchscreen-Treiber + Touch-Bedienung für RetroPie
# https://github.com/Retrust-dot/retropi_touch_addon
#
# Installation und Update mit einem Befehl (als Benutzer pi, ohne sudo):
#   curl -sSL https://raw.githubusercontent.com/Retrust-dot/retropi_touch_addon/main/install.sh | bash
#
# Optionen (als Umgebungsvariablen vor "bash"):
#   SKIP_DRIVER=1   Display-/Touch-Treiber nicht installieren/aktualisieren
#   FORCE_BUILD=1   EmulationStation auch dann neu bauen, wenn es schon aktuell ist
#   NO_REBOOT=1     am Ende nicht nach einem Neustart fragen
#   WIFI_COUNTRY=DE WLAN-Land (Standard DE)

set -o pipefail

ADDON_REPO="${ADDON_REPO:-https://github.com/Retrust-dot/retropi_touch_addon.git}"
ADDON_BRANCH="${ADDON_BRANCH:-main}"
DRIVER_RAW="${DRIVER_RAW:-https://raw.githubusercontent.com/EduardTele/display_hat_rpi/main}"
INSTALL_DIR=/opt/retropi-touch
ES_INST=/opt/retropie/supplementary/emulationstation-touch

info() { echo; echo ">>> $*"; }
warn() { echo "    WARNUNG: $*"; }
die()  { echo; echo "FEHLER: $*"; exit 1; }

ask() {   # ask "Frage" -> 0 = ja
    local a=""
    if [ -e /dev/tty ] && { true < /dev/tty; } 2>/dev/null; then
        read -r -p "$1 [J/n] " a < /dev/tty
    fi
    [[ ! "$a" =~ ^[nN] ]]
}

# ---------- Benutzer und Rechte ----------
if [ "$EUID" -eq 0 ]; then
    USER_NAME="${SUDO_USER:-pi}"
    AS_ROOT=()
else
    USER_NAME="$(id -un)"
    AS_ROOT=(sudo)
    echo "Für die Installation werden Root-Rechte gebraucht."
    if [ -e /dev/tty ]; then sudo -v < /dev/tty; else sudo -v; fi || die "Keine sudo-Rechte."
    # sudo-Zugang während der langen Installation aktiv halten
    ( while true; do sudo -n true 2>/dev/null; sleep 50; kill -0 "$$" 2>/dev/null || exit; done ) &
    KEEPALIVE=$!
    trap 'kill $KEEPALIVE 2>/dev/null' EXIT
fi
[ "$USER_NAME" = "root" ] && die "Bitte als normaler Benutzer (z. B. pi) starten, nicht als root."
USER_HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)"
[ -d "$USER_HOME" ] || die "Home-Verzeichnis von $USER_NAME nicht gefunden."
RPS="${RPS:-$USER_HOME/RetroPie-Setup}"

echo "=============================================="
echo " RetroPie Touch-Addon"
echo " Benutzer: $USER_NAME   RetroPie-Setup: $RPS"
echo "=============================================="

command -v git >/dev/null || "${AS_ROOT[@]}" apt-get install -y git || die "git fehlt."
command -v curl >/dev/null || "${AS_ROOT[@]}" apt-get install -y curl || die "curl fehlt."

# ---------- Addon herunterladen ----------
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"; [ -n "$KEEPALIVE" ] && kill $KEEPALIVE 2>/dev/null' EXIT
chmod 755 "$WORK"
info "[1/6] Lade das Touch-Addon..."
git clone -q --depth 1 -b "$ADDON_BRANCH" "$ADDON_REPO" "$WORK/addon" || die "Download von $ADDON_REPO fehlgeschlagen. Ist der Pi online?"
ADDON="$WORK/addon"

# ---------- 1. Display- und Touch-Treiber ----------
REBOOT=0
if [ "${SKIP_DRIVER:-0}" = "1" ]; then
    info "[2/6] Treiber übersprungen (SKIP_DRIVER=1)."
else
    info "[2/6] Installiere/aktualisiere den Display- und Touch-Treiber (display_hat_rpi)..."
    curl -fsSL "${DRIVER_RAW}/install.sh?nocache=$(date +%s)" -o "$WORK/driver-install.sh" || die "Treiber-Installer nicht erreichbar."
    mkdir -p "$WORK/driver"
    chmod 777 "$WORK/driver"
    # gespeicherte Einstellungen behalten, sonst Standardwerte
    if [ -f /etc/touch-driver.conf ]; then
        cp /etc/touch-driver.conf "$WORK/driver/settings.conf"
        echo "    Treiber ist schon installiert - gespeicherte Einstellungen werden behalten."
    else
        : > "$WORK/driver/settings.conf"
    fi
    chmod 644 "$WORK/driver/settings.conf"
    "${AS_ROOT[@]}" bash "$WORK/driver-install.sh" --install "$WORK/driver/settings.conf" "$WORK/driver" < /dev/null \
        || die "Treiber-Installation fehlgeschlagen."
    [ -f "$WORK/driver/reboot" ] && REBOOT=1
fi

# python3-evdev braucht der Touch-Dienst
python3 -c "import evdev" 2>/dev/null || "${AS_ROOT[@]}" apt-get install -y python3-evdev \
    || warn "python3-evdev konnte nicht installiert werden."

# ---------- 2. RetroPie-Setup ----------
info "[3/6] Bereite RetroPie-Setup vor..."
if [ ! -x "$RPS/retropie_packages.sh" ]; then
    echo "    RetroPie-Setup nicht gefunden - wird geklont."
    sudo -u "$USER_NAME" git clone --depth 1 https://github.com/RetroPie/RetroPie-Setup.git "$RPS" \
        || die "RetroPie-Setup konnte nicht geladen werden."
fi
# ältere Versionen dieses Addons (gleiche Modul-ID) entfernen
"${AS_ROOT[@]}" rm -rf "$RPS/ext/touch" "$RPS/ext/retropi-touch"
"${AS_ROOT[@]}" mkdir -p "$RPS/ext/retropi-touch"
"${AS_ROOT[@]}" cp -r "$ADDON/retropie/scriptmodules" "$RPS/ext/retropi-touch/"
"${AS_ROOT[@]}" chown -R "$USER_NAME:" "$RPS/ext/retropi-touch"

# ---------- 3. EmulationStation mit Touch bauen ----------
PATCH="$ADDON/retropie/scriptmodules/supplementary/emulationstation-touch/01-touch.diff"
NEW_SUM="$(sha256sum "$PATCH" | cut -d' ' -f1)"
OLD_SUM="$(cat "$INSTALL_DIR/es-patch.sha256" 2>/dev/null)"
if [ "${FORCE_BUILD:-0}" != "1" ] && [ "$NEW_SUM" = "$OLD_SUM" ] && [ -x "$ES_INST/emulationstation" ]; then
    info "[4/6] EmulationStation mit Touch ist schon aktuell."
else
    info "[4/6] Baue EmulationStation mit Touch-Bedienung (Pi 3: ca. 20-40 Minuten)..."
    ( cd "$RPS" && "${AS_ROOT[@]}" ./retropie_packages.sh emulationstation-touch ) \
        || warn "retropie_packages.sh meldet einen Fehler."
    if [ ! -x "$ES_INST/emulationstation" ]; then
        die "EmulationStation wurde nicht gebaut. Das Log liegt in $RPS/logs/"
    fi
    "${AS_ROOT[@]}" mkdir -p "$INSTALL_DIR"
    echo "$NEW_SUM" | "${AS_ROOT[@]}" tee "$INSTALL_DIR/es-patch.sha256" > /dev/null
fi

# ---------- 4. WLAN-Hilfe und Touch-Dienst (Textmenüs + Spielmenü) ----------
info "[5/6] Installiere WLAN-Hilfe, Touch-Dienst und Spielmenü..."
"${AS_ROOT[@]}" apt-get install -y python3-pil fonts-dejavu-core >/dev/null 2>&1 \
    || warn "python3-pil / fonts-dejavu-core konnten nicht installiert werden (Spielmenü braucht sie)."

# ältere Fassung des Dienstes entfernen
if [ -f /etc/systemd/system/retropi-touch-console.service ]; then
    "${AS_ROOT[@]}" systemctl disable --now retropi-touch-console.service >/dev/null 2>&1
    "${AS_ROOT[@]}" rm -f /etc/systemd/system/retropi-touch-console.service
fi
"${AS_ROOT[@]}" rm -f "$INSTALL_DIR/touch-console.py"

"${AS_ROOT[@]}" mkdir -p "$INSTALL_DIR/touchd"
"${AS_ROOT[@]}" rm -f "$INSTALL_DIR"/touchd/*.py
"${AS_ROOT[@]}" install -m 755 -o root -g root "$ADDON/files/wifi.sh" "$INSTALL_DIR/wifi.sh"
"${AS_ROOT[@]}" install -m 755 -o root -g root "$ADDON/files/helper.sh" "$INSTALL_DIR/helper.sh"
"${AS_ROOT[@]}" install -m 644 -o root -g root "$ADDON"/files/touchd/*.py "$INSTALL_DIR/touchd/"
"${AS_ROOT[@]}" chmod 755 "$INSTALL_DIR/touchd/touchd.py"
"${AS_ROOT[@]}" install -m 644 -o root -g root "$ADDON/files/retropi-touch.service" /etc/systemd/system/retropi-touch.service
[ -f "$ADDON/VERSION" ] && "${AS_ROOT[@]}" install -m 644 "$ADDON/VERSION" "$INSTALL_DIR/VERSION"

# RetroArch per Netzwerk-Befehl steuerbar machen (Pause, Speichern, Laden, Beenden aus dem Spielmenü)
RA_CFG=/opt/retropie/configs/all/retroarch.cfg
if [ -f "$RA_CFG" ]; then
    "${AS_ROOT[@]}" sed -i -e '/^[[:space:]]*network_cmd_enable[[:space:]]*=/d' -e '/^[[:space:]]*network_cmd_port[[:space:]]*=/d' "$RA_CFG"
    printf 'network_cmd_enable = "true"\nnetwork_cmd_port = "55355"\n' | "${AS_ROOT[@]}" tee -a "$RA_CFG" > /dev/null
else
    warn "$RA_CFG nicht gefunden - Speichern/Laden im Spielmenü geht erst, wenn RetroArch installiert ist."
fi

# Ordner für die Spielzeit
"${AS_ROOT[@]}" mkdir -p /opt/retropie/configs/all/retropi-touch

# Einstellungen des Addons (WLAN-Land, RetroPie-Benutzer)
OLD_COUNTRY="$(sed -n 's/^WIFI_COUNTRY=//p' /etc/retropi-touch.conf 2>/dev/null)"
printf 'WIFI_COUNTRY=%s\nRP_USER=%s\n' "${WIFI_COUNTRY:-${OLD_COUNTRY:-DE}}" "$USER_NAME" \
    | "${AS_ROOT[@]}" tee /etc/retropi-touch.conf > /dev/null

# EmulationStation und der Desktop dürfen die Hilfsskripte ohne Passwort als root starten
SUDOERS_TMP="$WORK/sudoers"
echo "$USER_NAME ALL=(root) NOPASSWD: $INSTALL_DIR/wifi.sh, $INSTALL_DIR/helper.sh" > "$SUDOERS_TMP"
if "${AS_ROOT[@]}" visudo -cf "$SUDOERS_TMP" >/dev/null 2>&1; then
    "${AS_ROOT[@]}" install -m 440 -o root -g root "$SUDOERS_TMP" /etc/sudoers.d/retropi-touch
else
    warn "sudoers-Eintrag ungültig, übersprungen."
fi

# Desktop: Verknüpfung "RetroPie" (zurück zu EmulationStation)
ICON="$INSTALL_DIR/retropie.svg"
if [ -f "$RPS/scriptmodules/supplementary/emulationstation/retropie.svg" ]; then
    "${AS_ROOT[@]}" install -m 644 "$RPS/scriptmodules/supplementary/emulationstation/retropie.svg" "$ICON"
else
    ICON="applications-games"
fi
DESKTOP_ENTRY="$WORK/retropie-touch.desktop"
cat > "$DESKTOP_ENTRY" <<EOF_DESKTOP
[Desktop Entry]
Type=Application
Name=RetroPie
Comment=Desktop beenden und zurück zu RetroPie (EmulationStation)
Exec=sudo -n $INSTALL_DIR/helper.sh to-es
Icon=$ICON
Terminal=false
Categories=Game;
EOF_DESKTOP
"${AS_ROOT[@]}" install -m 644 "$DESKTOP_ENTRY" /usr/share/applications/retropie-touch.desktop
DESK_DIR="$(sudo -u "$USER_NAME" xdg-user-dir DESKTOP 2>/dev/null)"
[ -z "$DESK_DIR" ] || [ "$DESK_DIR" = "$USER_HOME" ] && DESK_DIR="$USER_HOME/Desktop"
"${AS_ROOT[@]}" mkdir -p "$DESK_DIR"
"${AS_ROOT[@]}" install -m 755 -o "$USER_NAME" -g "$(id -gn "$USER_NAME")" "$DESKTOP_ENTRY" "$DESK_DIR/RetroPie.desktop"
"${AS_ROOT[@]}" chown "$USER_NAME:" "$DESK_DIR"
# Desktop-Symbole ohne Rückfrage "Ausführen?" starten (pcmanfm)
LIBFM="$USER_HOME/.config/libfm/libfm.conf"
"${AS_ROOT[@]}" mkdir -p "$(dirname "$LIBFM")"
if [ ! -f "$LIBFM" ]; then
    printf '[config]\nquick_exec=1\n' | "${AS_ROOT[@]}" tee "$LIBFM" > /dev/null
elif grep -q "^quick_exec=" "$LIBFM"; then
    "${AS_ROOT[@]}" sed -i 's/^quick_exec=.*/quick_exec=1/' "$LIBFM"
elif grep -q "^\[config\]" "$LIBFM"; then
    "${AS_ROOT[@]}" sed -i '/^\[config\]/a quick_exec=1' "$LIBFM"
else
    printf '\n[config]\nquick_exec=1\n' | "${AS_ROOT[@]}" tee -a "$LIBFM" > /dev/null
fi
"${AS_ROOT[@]}" chown -R "$USER_NAME:" "$USER_HOME/.config/libfm"

"${AS_ROOT[@]}" systemctl daemon-reload
"${AS_ROOT[@]}" systemctl enable retropi-touch.service >/dev/null 2>&1
"${AS_ROOT[@]}" systemctl restart retropi-touch.service || warn "Touch-Dienst startet erst nach dem Neustart."

# ---------- 5. Alte Einstellungen der ersten Touch-Version aufräumen ----------
info "[6/6] Räume alte Einstellungen auf..."
for f in /opt/retropie/configs/all/emulationstation/es_settings.cfg "$USER_HOME/.emulationstation/es_settings.cfg"; do
    [ -f "$f" ] || continue
    "${AS_ROOT[@]}" sed -i \
        -e '/name="TouchLongPressAction"/d' \
        -e '/name="TouchLongPressTime"/d' \
        -e '/name="TouchSwipeStep"/d' "$f"
done

echo
echo "=============================================="
echo " Fertig!"
echo "  - Touch-Bedienung in EmulationStation"
echo "  - WLAN: Hauptmenü -> WLAN  oder  RetroPie -> WIFI"
echo "  - Touch in den Textmenüs (RetroPie-Setup, raspi-config, ...)"
echo "  - Im Spiel: auf den Bildschirm tippen öffnet das Spielmenü"
echo "  - Von oben herunterziehen: Lautstärke und Helligkeit"
echo "  - Hauptmenü -> DESKTOP, zurück mit dem Symbol RetroPie auf dem Desktop"
echo "=============================================="

if [ "${NO_REBOOT:-0}" != "1" ]; then
    if [ "$REBOOT" = "1" ]; then
        echo "Für den Display-Treiber ist ein Neustart nötig."
    fi
    if ask "Jetzt neu starten?"; then
        "${AS_ROOT[@]}" reboot
    else
        echo "Bitte später neu starten: sudo reboot"
    fi
fi
