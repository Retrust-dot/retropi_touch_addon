# -*- coding: utf-8 -*-
"""Systemfunktionen für das Spielmenü: laufendes Spiel, RetroArch, Lautstärke, Helligkeit, Spielzeit."""

import json
import os
import re
import signal
import socket
import subprocess
import time
import xml.etree.ElementTree as ET

RUNCOMMAND_INFO = "/dev/shm/runcommand.info"
DRIVER_CONF = "/etc/touch-driver.conf"
ADDON_CONF = "/etc/retropi-touch.conf"
PLAYTIME_FILE = "/opt/retropie/configs/all/retropi-touch/playtime.json"
RA_PORT = 55355

# Prozesse rund um den Emulator, die selbst nicht der Emulator sind
HELPER_COMMS = {"bash", "sh", "dash", "sleep", "timeout", "tee", "cat", "dialog", "whiptail",
                "xinit", "Xorg", "X", "openbox", "matchbox-window", "unclutter", "sudo", "stdbuf"}


def log(msg):
    print(msg, flush=True)


def read_conf(path):
    values = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    values[k.strip()] = v.strip().strip('"')
    except OSError:
        pass
    return values


def rp_user():
    return read_conf(ADDON_CONF).get("RP_USER", "pi")


# ------------------------------------------------------------------ Prozesse

def _proc_list():
    procs = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % pid) as f:
                stat = f.read()
            # comm steht in Klammern und kann Leerzeichen enthalten
            comm = stat[stat.index("(") + 1:stat.rindex(")")]
            rest = stat[stat.rindex(")") + 2:].split()
            if rest[0] == "Z":
                continue        # beendet, nur noch nicht abgeholt
            ppid = int(rest[1])
            start = int(rest[19])
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            procs[int(pid)] = (ppid, comm, cmd, start)
        except (OSError, ValueError, IndexError):
            continue
    return procs


def _boot_time():
    with open("/proc/stat") as f:
        for line in f:
            if line.startswith("btime"):
                return int(line.split()[1])
    return 0


class Game:
    """Das laufende Spiel (von runcommand gestartet)."""

    def __init__(self, pid, comm, start, system, emulator, rom):
        self.pid = pid
        self.comm = comm
        self.started = start          # Unix-Zeit
        self.system = system
        self.emulator = emulator
        self.rom = rom
        self.is_retroarch = comm.lower().startswith("retroarch")
        self.title = game_title(system, rom)

    def key(self):
        return (self.pid, self.started)


def running_game():
    """Sucht den Emulator unter runcommand. None, wenn kein Spiel läuft."""
    procs = _proc_list()
    rc = [pid for pid, p in procs.items() if "runcommand.sh" in p[2] and p[1] in ("bash", "runcommand.sh")]
    if not rc:
        return None
    children = {}
    for pid, p in procs.items():
        children.setdefault(p[0], []).append(pid)
    # alle Nachfahren von runcommand
    cands = []
    stack = list(rc)
    while stack:
        pid = stack.pop()
        for c in children.get(pid, []):
            stack.append(c)
            ppid, comm, cmd, start = procs[c]
            if comm in HELPER_COMMS or "joy2key" in cmd or "runcommand" in cmd:
                continue
            if comm.startswith("python") and not cmd:
                continue
            cands.append((start, c, comm))
    if not cands:
        return None
    # der zuletzt gestartete ist der Emulator
    start, pid, comm = max(cands)
    hz = os.sysconf("SC_CLK_TCK")
    started = _boot_time() + start / float(hz)
    system = emulator = rom = ""
    try:
        with open(RUNCOMMAND_INFO) as f:
            lines = f.read().split("\n")
        system, emulator, rom = (lines + ["", "", ""])[:3]
    except OSError:
        pass
    return Game(pid, comm, started, system, emulator, rom)


def pause_process(game, pause):
    """Nicht-RetroArch-Emulatoren werden beim Öffnen des Menüs angehalten."""
    try:
        os.kill(game.pid, signal.SIGSTOP if pause else signal.SIGCONT)
    except OSError:
        pass


def quit_game(game):
    if game.is_retroarch and ra_command("QUIT"):
        # RetroArch beendet sich sauber (speichert SRAM)
        for _ in range(30):
            time.sleep(0.1)
            if not os.path.exists("/proc/%d" % game.pid):
                return
    try:
        os.kill(game.pid, signal.SIGCONT)
        os.kill(game.pid, signal.SIGTERM)
    except OSError:
        return
    for _ in range(30):
        time.sleep(0.1)
        if not os.path.exists("/proc/%d" % game.pid):
            return
    try:
        os.kill(game.pid, signal.SIGKILL)
    except OSError:
        pass


# ------------------------------------------------------------------ Spieltitel

def game_title(system, rom):
    if not rom:
        return "Spiel"
    base = os.path.basename(rom)
    # Name aus der gamelist.xml von EmulationStation
    for gl in ("/opt/retropie/configs/all/emulationstation/gamelists/%s/gamelist.xml" % system,
               os.path.join(os.path.dirname(rom), "gamelist.xml")):
        try:
            root = ET.parse(gl).getroot()
        except (OSError, ET.ParseError):
            continue
        for g in root.iter("game"):
            p = (g.findtext("path") or "").strip()
            if p and os.path.basename(p) == base:
                name = (g.findtext("name") or "").strip()
                if name:
                    return name
    name = os.path.splitext(base)[0]
    name = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", name).strip()
    return name or base


# ------------------------------------------------------------------ RetroArch

def ra_command(cmd, want_reply=False, timeout=0.4):
    """Schickt einen Befehl an RetroArch (network_cmd_enable muss an sein)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(timeout)
        s.sendto(cmd.encode(), ("127.0.0.1", RA_PORT))
        if not want_reply:
            s.close()
            return True
        data, _ = s.recvfrom(4096)
        s.close()
        return data.decode("utf-8", "replace").strip()
    except OSError:
        return None if want_reply else False


def ra_paused():
    """True/False, oder None wenn RetroArch nicht antwortet."""
    r = ra_command("GET_STATUS", want_reply=True)
    if not r or not r.startswith("GET_STATUS"):
        return None
    return " PAUSED" in r


def ra_set_pause(pause):
    state = ra_paused()
    if state is None:
        # alte RetroArch-Version ohne GET_STATUS: einfach umschalten
        ra_command("PAUSE_TOGGLE")
        return True
    if state != pause:
        ra_command("PAUSE_TOGGLE")
    return True


# ------------------------------------------------------------------ Lautstärke

_mixer_control = None


def _amixer(args):
    user = rp_user()
    cmd = ["amixer"] + args
    if os.geteuid() == 0 and user != "root":
        # als RetroPie-Benutzer, damit dessen ~/.asoundrc (gewählte Soundkarte) gilt
        cmd = ["sudo", "-u", user, "-H"] + cmd
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=3, universal_newlines=True).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def mixer_control():
    global _mixer_control
    if _mixer_control:
        return _mixer_control
    out = _amixer(["scontrols"])
    names = re.findall(r"Simple mixer control '([^']+)'", out)
    for pref in ("PCM", "Master", "Headphone", "HDMI", "Speaker", "Digital", "Lineout"):
        if pref in names:
            _mixer_control = pref
            return pref
    _mixer_control = names[0] if names else None
    return _mixer_control


def get_volume():
    ctl = mixer_control()
    if not ctl:
        return None
    m = re.findall(r"\[(\d+)%\]", _amixer(["get", ctl]))
    return int(m[0]) if m else None


def set_volume(percent):
    ctl = mixer_control()
    if not ctl:
        return None
    _amixer(["-q", "set", ctl, "%d%%" % max(0, min(100, int(percent))), "unmute"])
    return int(percent)


def change_volume(delta):
    ctl = mixer_control()
    if not ctl:
        return None
    sign = "+" if delta > 0 else "-"
    _amixer(["-q", "set", ctl, "%d%%%s" % (abs(delta), sign), "unmute"])
    return get_volume()


# ------------------------------------------------------------------ Helligkeit

PWM_DIR = "/sys/class/pwm/pwmchip0/pwm0"


def get_brightness():
    """Helligkeit in Prozent, wie sie der Touch-Treiber verwendet (MAX_BRIGHTNESS)."""
    try:
        return int(float(read_conf(DRIVER_CONF).get("MAX_BRIGHTNESS", "76")))
    except ValueError:
        return 76


def set_brightness_live(percent):
    """Setzt das Hintergrundlicht sofort (Hardware-PWM, invertiert wie im Treiber)."""
    try:
        with open(PWM_DIR + "/period") as f:
            period = int(f.read().strip())
        duty = int(period * (1.0 - percent / 100.0))
        with open(PWM_DIR + "/duty_cycle", "w") as f:
            f.write(str(max(0, min(period, duty))))
        return True
    except (OSError, ValueError):
        return False


def save_brightness(percent):
    """Speichert die Helligkeit in der Treiber-Einstellung und lässt den Treiber sie neu laden."""
    try:
        with open(DRIVER_CONF) as f:
            lines = f.read().split("\n")
    except OSError:
        lines = []
    found = False
    for i, line in enumerate(lines):
        if line.strip().startswith("MAX_BRIGHTNESS="):
            lines[i] = "MAX_BRIGHTNESS=%d" % percent
            found = True
        elif line.strip().startswith("DIM_BRIGHTNESS="):
            # gedimmt darf nicht heller sein als normal
            try:
                if int(float(line.split("=", 1)[1])) > percent:
                    lines[i] = "DIM_BRIGHTNESS=%d" % percent
            except ValueError:
                pass
    if not found:
        lines.append("MAX_BRIGHTNESS=%d" % percent)
    try:
        with open(DRIVER_CONF, "w") as f:
            f.write("\n".join(l for l in lines if l is not None).rstrip("\n") + "\n")
    except OSError as err:
        log("Helligkeit konnte nicht gespeichert werden: %s" % err)
        return
    # der Treiber liest seine Einstellungen nur beim Start
    subprocess.Popen(["systemctl", "restart", "touch.service"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ------------------------------------------------------------------ Spielzeit

class PlayTime:
    """Gesamtspielzeit je Spiel (Sekunden), gespeichert als JSON."""

    def __init__(self, path=PLAYTIME_FILE):
        self.path = path
        self.data = {}
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def total(self, rom):
        return float(self.data.get(rom, {}).get("seconds", 0))

    def add(self, rom, seconds):
        if not rom or seconds <= 0:
            return
        entry = self.data.setdefault(rom, {"seconds": 0})
        entry["seconds"] = round(float(entry.get("seconds", 0)) + seconds, 1)
        entry["last"] = int(time.time())

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as err:
            log("Spielzeit konnte nicht gespeichert werden: %s" % err)


def fmt_duration(seconds):
    seconds = int(max(0, seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    if h:
        return "%d:%02d:%02d" % (h, m, s)
    return "%d:%02d" % (m, s)
