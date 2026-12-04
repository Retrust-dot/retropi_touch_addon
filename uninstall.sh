#!/bin/bash
# Entfernt das RetroPie Touch-Addon und installiert wieder das normale EmulationStation.
# Der Display-/Touch-Treiber (display_hat_rpi) bleibt installiert.
#   curl -sSL https://raw.githubusercontent.com/Retrust-dot/retropi_touch_addon/main/uninstall.sh | bash

if [ "$EUID" -eq 0 ]; then
    USER_NAME="${SUDO_USER:-pi}"; AS_ROOT=()
else
    USER_NAME="$(id -un)"; AS_ROOT=(sudo)
    if [ -e /dev/tty ]; then sudo -v < /dev/tty; else sudo -v; fi || { echo "Keine sudo-Rechte."; exit 1; }
fi
USER_HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)"
RPS="${RPS:-$USER_HOME/RetroPie-Setup}"

echo ">>> Stoppe den Touch-Dienst..."
"${AS_ROOT[@]}" systemctl disable --now retropi-touch.service retropi-touch-console.service 2>/dev/null
"${AS_ROOT[@]}" rm -f /etc/systemd/system/retropi-touch.service /etc/systemd/system/retropi-touch-console.service \
    /etc/sudoers.d/retropi-touch /etc/retropi-touch.conf
"${AS_ROOT[@]}" systemctl daemon-reload

echo ">>> Installiere wieder das normale EmulationStation..."
if [ -x "$RPS/retropie_packages.sh" ]; then
    # _auto_: fertiges Paket, wenn es eines gibt, sonst aus dem Quellcode
    ( cd "$RPS" && "${AS_ROOT[@]}" ./retropie_packages.sh emulationstation _auto_ )
    "${AS_ROOT[@]}" rm -rf "$RPS/ext/retropi-touch" "$RPS/ext/touch"
    "${AS_ROOT[@]}" rm -rf /opt/retropie/supplementary/emulationstation-touch
else
    echo "    RetroPie-Setup nicht gefunden ($RPS) - bitte EmulationStation selbst neu installieren."
fi

"${AS_ROOT[@]}" rm -f /usr/share/applications/retropie-touch.desktop
DESK_DIR="$(sudo -u "$USER_NAME" xdg-user-dir DESKTOP 2>/dev/null)"
[ -n "$DESK_DIR" ] && "${AS_ROOT[@]}" rm -f "$DESK_DIR/RetroPie.desktop"
"${AS_ROOT[@]}" rm -f "$USER_HOME/Desktop/RetroPie.desktop"
"${AS_ROOT[@]}" rm -rf /opt/retropi-touch
echo
echo "Fertig. Bitte neu starten: sudo reboot"
