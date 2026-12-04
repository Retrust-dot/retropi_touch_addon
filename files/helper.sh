#!/bin/bash
# Hilfsprogramm von retropi_touch_addon (läuft als root, per sudo aus EmulationStation / vom Desktop)
#
#   helper.sh brightness-get        -> Helligkeit in Prozent (MAX_BRIGHTNESS des Touch-Treibers)
#   helper.sh brightness-set N      -> Hintergrundlicht sofort auf N % (ohne Speichern)
#   helper.sh brightness-save N     -> N % speichern, Touch-Treiber übernimmt es (kurzer Neustart)
#   helper.sh to-desktop            -> EmulationStation verlassen, Desktop (lightdm) zeigen
#   helper.sh to-es                 -> Desktop beenden, zurück zu RetroPie / EmulationStation

DRIVER_CONF=/etc/touch-driver.conf
PWM=/sys/class/pwm/pwmchip0/pwm0
LOG=/tmp/retropi-touch-helper.log

clamp() {
    local v="${1//[^0-9]/}"
    [ -z "$v" ] && v=76
    (( v < 5 )) && v=5
    (( v > 100 )) && v=100
    echo "$v"
}

brightness_get() {
    local v
    v="$(sed -n 's/^MAX_BRIGHTNESS=//p' "$DRIVER_CONF" 2>/dev/null | tail -n1)"
    clamp "${v%%.*}"
}

brightness_set() {
    local p period
    p="$(clamp "$1")"
    period="$(cat "$PWM/period" 2>/dev/null)" || return 1
    # das Licht ist invertiert angeschlossen (wie im Touch-Treiber)
    echo $(( period * (100 - p) / 100 )) > "$PWM/duty_cycle"
}

brightness_save() {
    local p
    p="$(clamp "$1")"
    brightness_set "$p"
    touch "$DRIVER_CONF"
    if grep -q "^MAX_BRIGHTNESS=" "$DRIVER_CONF"; then
        sed -i "s/^MAX_BRIGHTNESS=.*/MAX_BRIGHTNESS=$p/" "$DRIVER_CONF"
    else
        echo "MAX_BRIGHTNESS=$p" >> "$DRIVER_CONF"
    fi
    # gedimmt darf nicht heller sein als normal
    local d
    d="$(sed -n 's/^DIM_BRIGHTNESS=//p' "$DRIVER_CONF" | tail -n1)"
    d="${d%%.*}"
    if [ -n "$d" ] && (( d > p )); then
        sed -i "s/^DIM_BRIGHTNESS=.*/DIM_BRIGHTNESS=$p/" "$DRIVER_CONF"
    fi
    # der Treiber liest seine Einstellungen nur beim Start
    ( sleep 0.3; systemctl restart touch.service ) >/dev/null 2>&1 &
}

# im Hintergrund weiterlaufen, auch wenn das aufrufende Programm (ES / Desktop) beendet wird
detach() {
    setsid nohup "$0" "$@" >>"$LOG" 2>&1 < /dev/null &
}

do_to_desktop() {
    # warten, bis EmulationStation weg ist (sonst liegt sein Bild über dem Desktop)
    for _ in $(seq 1 50); do
        pgrep -f "/opt/retropie/supplementary/emulationstation" >/dev/null || break
        sleep 0.2
    done
    pkill -f "/opt/retropie/supplementary/emulationstation" 2>/dev/null
    if ! command -v lightdm >/dev/null 2>&1 && [ ! -x /usr/sbin/lightdm ]; then
        echo "$(date) lightdm nicht installiert - zurück zu EmulationStation"
        systemctl restart getty@tty1
        return
    fi
    if systemctl is-active --quiet lightdm; then
        systemctl restart lightdm
    else
        systemctl start lightdm
    fi
    sleep 2
    chvt 7
}

do_to_es() {
    systemctl stop lightdm
    sleep 1
    chvt 1
    # neue Anmeldung auf tty1 -> RetroPie startet EmulationStation automatisch
    systemctl restart getty@tty1
}

case "$1" in
    brightness-get)  brightness_get ;;
    brightness-set)  brightness_set "$2" ;;
    brightness-save) brightness_save "$2" ;;
    to-desktop)      detach _to-desktop ;;
    to-es)           detach _to-es ;;
    _to-desktop)     do_to_desktop ;;
    _to-es)          do_to_es ;;
    *) echo "usage: $0 brightness-get|brightness-set N|brightness-save N|to-desktop|to-es"; exit 1 ;;
esac
