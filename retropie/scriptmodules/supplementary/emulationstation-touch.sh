#!/usr/bin/env bash

# EmulationStation mit Touch-Bedienung (retropi_touch_addon)
# https://github.com/Retrust-dot/retropi_touch_addon
#
# Baut das RetroPie-EmulationStation aus dem Quellcode und spielt 01-touch.diff ein:
#  - Listen und Menüs folgen dem Finger (mit Schwung), Antippen wählt / startet
#  - Knöpfe "Zurück" und "Menü" am Bildschirmrand, Tippen neben ein Menü schließt es
#  - langes Drücken auf ein Spiel = Spieloptionen
#  - Bildschirmtastatur für alle Texteingaben
#  - WLAN-Fenster (auch über RetroPie-Menü -> WIFI)

rp_module_id="emulationstation-touch"
rp_module_desc="EmulationStation mit Touch-Bedienung (retropi_touch_addon)"
rp_module_licence="MIT https://raw.githubusercontent.com/RetroPie/EmulationStation/master/LICENSE.md"
# auf den getesteten Stand festgelegt, damit der Patch immer passt
rp_module_repo="git https://github.com/RetroPie/EmulationStation stable a31c36a"
rp_module_section="exp"
rp_module_flags="frontend"

function _update_hook_emulationstation-touch() {
    _update_hook_emulationstation
}

function depends_emulationstation-touch() {
    depends_emulationstation
}

function sources_emulationstation-touch() {
    gitPullOrClone
    applyPatch "$md_data/01-touch.diff"
}

function build_emulationstation-touch() {
    build_emulationstation
}

function install_emulationstation-touch() {
    install_emulationstation
}

function configure_emulationstation-touch() {
    # es kann nur ein EmulationStation installiert sein - die anderen entfernen, Einstellungen bleiben
    rp_callModule "emulationstation" remove
    rmDirExists "$rootdir/$md_type/emulationstation-dev"
    configure_emulationstation
}

function remove_emulationstation-touch() {
    remove_emulationstation
}

function gui_emulationstation-touch() {
    gui_emulationstation
}
