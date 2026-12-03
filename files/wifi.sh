#!/bin/bash
# WLAN-Hilfsprogramm für das Touch-WLAN-Fenster in EmulationStation (retropi_touch_addon).
#
#   wifi.sh status            -> STATE<TAB>connected|disconnected|nowifi, SSID<TAB>..., IP<TAB>...
#   wifi.sh scan              -> je Netz: SSID<TAB>SIGNAL(0-100)<TAB>SECURED(0/1)<TAB>CONNECTED(0/1)
#   wifi.sh connect           -> liest SSID (Zeile 1) und Passwort (Zeile 2) von stdin
#                                Ausgabe: OK<TAB>IP  oder  ERROR<TAB>Meldung
#   wifi.sh forget            -> liest SSID von stdin, entfernt das Netz
#
# Unterstützt wpa_supplicant/dhcpcd (Buster, Bullseye) und NetworkManager (Bookworm, Trixie).

CONF=/etc/retropi-touch.conf
WIFI_COUNTRY=DE
[ -f "$CONF" ] && . "$CONF"

WPA_CONF=/etc/wpa_supplicant/wpa_supplicant.conf
TAB=$'\t'

iface() {
    local d
    for d in /sys/class/net/*; do
        [ -d "$d/wireless" ] && { basename "$d"; return 0; }
    done
    return 1
}

use_nm() {
    command -v nmcli >/dev/null 2>&1 && systemctl is-active --quiet NetworkManager 2>/dev/null
}

ip_of() {
    ip -4 -o addr show "$1" 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -n1
}

# dBm -> 0..100
dbm_to_pct() {
    local p=$(( 2 * ($1 + 100) ))
    (( p > 100 )) && p=100
    (( p < 0 )) && p=0
    echo "$p"
}

prepare() {
    # WLAN darf nicht blockiert sein und braucht ein Land
    rfkill unblock wifi 2>/dev/null
    if ! use_nm && [ -f "$WPA_CONF" ] && ! grep -q "^country=" "$WPA_CONF"; then
        if command -v raspi-config >/dev/null 2>&1; then
            raspi-config nonint do_wifi_country "$WIFI_COUNTRY" >/dev/null 2>&1
        else
            sed -i "1i country=$WIFI_COUNTRY" "$WPA_CONF"
        fi
    fi
    ip link set "$IF" up >/dev/null 2>&1
}

# ---------------- NetworkManager ----------------
nm_status() {
    local ssid
    ssid="$(nmcli -t -f ACTIVE,SSID dev wifi 2>/dev/null | sed -n 's/^yes://p' | head -n1 | sed 's/\\:/:/g')"
    if [ -n "$ssid" ]; then
        echo "STATE${TAB}connected"; echo "SSID${TAB}${ssid}"; echo "IP${TAB}$(ip_of "$IF")"
    else
        echo "STATE${TAB}disconnected"
    fi
}

nm_scan() {
    nmcli -t -f IN-USE,SIGNAL,SECURITY,SSID dev wifi list --rescan yes 2>/dev/null |
    while IFS= read -r line; do
        # Felder sind mit ':' getrennt, ':' im Namen ist als '\:' maskiert
        line="${line//\\:/$'\x01'}"
        IFS=':' read -r inuse signal security ssid <<< "$line"
        ssid="${ssid//$'\x01'/:}"
        [ -z "$ssid" ] && continue
        local sec=1 con=0
        [ -z "$security" ] || [ "$security" = "--" ] && sec=0
        [ "$inuse" = "*" ] && con=1
        echo "${ssid}${TAB}${signal}${TAB}${sec}${TAB}${con}"
    done | sort -t"$TAB" -k2,2nr | awk -F'\t' '!seen[$1]++'
}

nm_connect() {
    local out
    nmcli connection delete id "$SSID" >/dev/null 2>&1
    if [ -n "$PSK" ]; then
        out="$(nmcli dev wifi connect "$SSID" password "$PSK" ifname "$IF" 2>&1)"
    else
        out="$(nmcli dev wifi connect "$SSID" ifname "$IF" 2>&1)"
    fi
    if [ $? -ne 0 ]; then
        nmcli connection delete id "$SSID" >/dev/null 2>&1
        echo "ERROR${TAB}Verbindung fehlgeschlagen. Passwort richtig? (${out##*: })"
        return 1
    fi
    wait_ip
}

nm_forget() {
    nmcli connection delete id "$SSID" >/dev/null 2>&1
    echo "OK${TAB}"
}

# ---------------- wpa_supplicant ----------------
wpa() { wpa_cli -i "$IF" "$@" 2>/dev/null; }

wpa_running() {
    wpa ping | grep -q PONG
}

wpa_start() {
    wpa_running && return 0
    # wpa_supplicant läuft noch nicht (z. B. noch nie ein Netz eingerichtet)
    if [ ! -f "$WPA_CONF" ]; then
        printf 'ctrl_interface=DIR=/var/run/wpa_supplicant GROUP=netdev\nupdate_config=1\ncountry=%s\n' "$WIFI_COUNTRY" > "$WPA_CONF"
        chmod 600 "$WPA_CONF"
    fi
    grep -q "^update_config=1" "$WPA_CONF" || sed -i '1i update_config=1' "$WPA_CONF"
    wpa_supplicant -B -i "$IF" -c "$WPA_CONF" >/dev/null 2>&1
    sleep 2
    wpa_running
}

wpa_status() {
    local st ssid state
    st="$(wpa status)"
    state="$(sed -n 's/^wpa_state=//p' <<< "$st")"
    ssid="$(sed -n 's/^ssid=//p' <<< "$st")"
    if [ "$state" = "COMPLETED" ] && [ -n "$ssid" ]; then
        echo "STATE${TAB}connected"; echo "SSID${TAB}${ssid}"; echo "IP${TAB}$(ip_of "$IF")"
    else
        echo "STATE${TAB}disconnected"
    fi
}

wpa_scan() {
    local cur
    cur="$(wpa status | sed -n 's/^ssid=//p')"
    wpa scan >/dev/null
    sleep 4
    wpa scan_results | tail -n +2 |
    while IFS="$TAB" read -r bssid freq level flags ssid; do
        [ -z "$ssid" ] && continue
        [[ "$ssid" == *'\x00'* ]] && continue
        local sec=0 con=0
        [[ "$flags" =~ WPA|WEP|RSN|SAE ]] && sec=1
        [ "$ssid" = "$cur" ] && con=1
        echo "${ssid}${TAB}$(dbm_to_pct "$level")${TAB}${sec}${TAB}${con}"
    done | sort -t"$TAB" -k2,2nr | awk -F'\t' '!seen[$1]++'
}

wpa_remove_ssid() {
    local id
    for id in $(wpa list_networks | tail -n +2 | awk -F'\t' -v s="$1" '$2==s {print $1}'); do
        wpa remove_network "$id" >/dev/null
    done
}

wpa_connect() {
    local id hex psk i state
    if [ -n "$PSK" ]; then
        if [ ${#PSK} -lt 8 ] || [ ${#PSK} -gt 63 ]; then
            echo "ERROR${TAB}Das Passwort muss 8 bis 63 Zeichen lang sein."
            return 1
        fi
        psk="$(wpa_passphrase "$SSID" "$PSK" | sed -n 's/^[[:space:]]*psk=\([0-9a-f]\{64\}\)$/\1/p')"
        if [ -z "$psk" ]; then
            echo "ERROR${TAB}Passwort konnte nicht verarbeitet werden."
            return 1
        fi
    fi

    wpa_remove_ssid "$SSID"
    id="$(wpa add_network | tail -n1)"
    if ! [[ "$id" =~ ^[0-9]+$ ]]; then
        echo "ERROR${TAB}wpa_supplicant antwortet nicht."
        return 1
    fi
    # Name als Hex, so sind auch Anführungszeichen o. ä. im Namen kein Problem
    hex="$(printf '%s' "$SSID" | od -An -tx1 | tr -d ' \n')"
    wpa set_network "$id" ssid "$hex" >/dev/null
    wpa set_network "$id" scan_ssid 1 >/dev/null
    if [ -n "$psk" ]; then
        wpa set_network "$id" psk "$psk" >/dev/null
    else
        wpa set_network "$id" key_mgmt NONE >/dev/null
    fi
    wpa select_network "$id" >/dev/null

    for i in $(seq 1 30); do
        state="$(wpa status | sed -n 's/^wpa_state=//p')"
        [ "$state" = "COMPLETED" ] && break
        sleep 1
    done

    # select_network hat die anderen Netze deaktiviert - wieder einschalten
    wpa enable_network all >/dev/null

    if [ "$state" != "COMPLETED" ]; then
        wpa remove_network "$id" >/dev/null
        wpa save_config >/dev/null
        wpa reassociate >/dev/null
        echo "ERROR${TAB}Verbindung fehlgeschlagen. Ist das Passwort richtig?"
        return 1
    fi

    wpa save_config >/dev/null || echo "WARN${TAB}Netz konnte nicht dauerhaft gespeichert werden." >&2
    wait_ip
}

wpa_forget() {
    wpa_remove_ssid "$SSID"
    wpa save_config >/dev/null
    echo "OK${TAB}"
}

wait_ip() {
    local i ip
    for i in $(seq 1 20); do
        ip="$(ip_of "$IF")"
        [ -n "$ip" ] && { echo "OK${TAB}${ip}"; return 0; }
        sleep 1
    done
    echo "OK${TAB}"
    return 0
}

# ---------------- main ----------------
IF="${WIFI_IFACE:-$(iface)}"
if [ -z "$IF" ]; then
    case "$1" in
        status) echo "STATE${TAB}nowifi" ;;
        scan) ;;
        *) echo "ERROR${TAB}Kein WLAN-Adapter gefunden." ;;
    esac
    exit 0
fi

if [ "$1" = "connect" ] || [ "$1" = "forget" ]; then
    IFS= read -r SSID
    IFS= read -r PSK
fi

prepare
if use_nm; then
    case "$1" in
        status)  nm_status ;;
        scan)    nm_scan ;;
        connect) nm_connect ;;
        forget)  nm_forget ;;
        *) echo "usage: $0 status|scan|connect|forget"; exit 1 ;;
    esac
else
    if ! wpa_start; then
        [ "$1" = "status" ] && { echo "STATE${TAB}disconnected"; exit 0; }
        [ "$1" = "scan" ] && exit 0
        echo "ERROR${TAB}wpa_supplicant läuft nicht."
        exit 1
    fi
    case "$1" in
        status)  wpa_status ;;
        scan)    wpa_scan ;;
        connect) wpa_connect ;;
        forget)  wpa_forget ;;
        *) echo "usage: $0 status|scan|connect|forget"; exit 1 ;;
    esac
fi
