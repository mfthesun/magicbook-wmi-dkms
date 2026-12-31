#!/usr/bin/python3
"""honor-dra-helper: userspace part of the HONOR MagicBook Pro 16 (DRA-XX) fixes.

1. Auto keyboard backlight: while the driver's auto_mode is 1 (Fn+Space into
   "auto", or `echo 1 > .../auto_mode`), read the ambient light sensor and
   write a backlight level to auto_level, like the Windows HONOR software.
2. Camera key (F8, KEY_CAMERA_ACCESS_TOGGLE): enable/disable the webcam
   by toggling its USB "authorized" flag, with a desktop notification.
3. Refresh rate key (Fn+R, KEY_REFRESH_RATE_TOGGLE): cycle built-in display
   refresh rate (e.g. 60 <-> 120 <-> 165 Hz) via Mutter DisplayConfig + OSD.

Stdlib + PyGObject (for DisplayConfig). Settings: /etc/honor-dra-helper.conf. Run with --debug to print lux.
"""
import glob, json, os, re, shutil, struct, subprocess, sys, threading, time

DEBUG = "--debug" in sys.argv
CONF = {
    "INTERVAL": 5.0,      # seconds between sensor reads (matches Windows osdservice.exe)
    "STOP_TIMEOUT": -1,   # seconds before auto-off (>=0 applies on start, -1 leaves EC as-is)
    "CAMERA_ID": "3277:009f",
}
# Exact Windows osdservice.exe (11.0.4.49) 3-ladder hysteresis table: (min_lux, max_lux, kblf)
LADDERS = [
    (0.0, 110.0, 60),
    (90.0, 260.0, 30),
    (240.0, float("inf"), 0),
]
LED = "/sys/class/leds/platform::kbd_backlight"
OSD_TRIGGER_PATH = "/run/honor-dra-osd"
KEY_REFRESH_RATE_TOGGLE = 0x232
KEY_CAMERA_ACCESS_TOGGLE = 0x24D
EV_KEY = 1


def log(*a):
    print(*a, flush=True)


def load_conf(path="/etc/honor-dra-helper.conf"):
    try:
        with open(path) as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if "=" in line:
                    k, v = (x.strip() for x in line.split("=", 1))
                    if k in CONF:
                        CONF[k] = type(CONF[k])(v)
    except (FileNotFoundError, ValueError):
        pass


def rd(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def wr(path, value):
    with open(path, "w") as f:
        f.write(str(value))


# ---------- 1. auto keyboard backlight ----------

def find_als():
    for name in glob.glob("/sys/bus/iio/devices/iio:device*/name"):
        if "als" in rd(name, "").lower():
            d = os.path.dirname(name)
            raw = d + "/in_illuminance_raw"
            if os.path.exists(raw):
                scale = float(rd(d + "/in_illuminance_scale", "1") or 1)
                offset = float(rd(d + "/in_illuminance_offset", "0") or 0)
                return raw, scale, offset
    return None


def apply_stop_timeout():
    sec = CONF["STOP_TIMEOUT"]
    if sec < 0 or not os.path.exists(LED + "/stop_timeout"):
        return
    try:
        wr(LED + "/stop_timeout", sec)
        log("stop_timeout set to", sec)
    except OSError as e:
        log("stop_timeout write failed:", e)


def select_ladder_step(ladder, lux, ladders=LADDERS):
    """Return next hysteresis ladder index for ambient lux given current ladder."""
    lo, hi, _ = ladders[ladder]
    if lux < lo or lux > hi:
        for idx, (l_lo, l_hi, _) in enumerate(ladders):
            if l_lo <= lux <= l_hi:
                return idx
    return ladder


def backlight_loop():
    apply_stop_timeout()
    if not os.path.exists(LED + "/auto_level"):
        log("auto backlight: driver without auto_level, disabled")
        return
    als = None
    warned = False
    while not als:
        als = find_als()
        if not als:
            if not warned:
                log("auto backlight: waiting for ALS sensor")
                warned = True
            time.sleep(5)
    raw, scale, offset = als
    log(f"auto backlight: sensor {raw} scale {scale} offset {offset}")
    ladder, cur = 0, None
    while True:
        if rd(LED + "/auto_mode") != "1":
            ladder, cur = 0, None
            time.sleep(CONF["INTERVAL"])
            continue
        try:
            lux = (float(rd(raw)) + offset) * scale
        except (TypeError, ValueError):
            time.sleep(CONF["INTERVAL"])
            continue
        ladder = select_ladder_step(ladder, lux)
        new = LADDERS[ladder][2]
        if DEBUG:
            log(f"lux {lux:8.2f} ladder {ladder} level {cur} -> {new}")
        if cur is None or new != cur:
            try:
                wr(LED + "/auto_level", new)
                cur = new
            except OSError as e:
                log("auto_level write failed:", e)
        time.sleep(CONF["INTERVAL"])


# ---------- 2. camera key ----------

def find_input(name):
    block = {}
    try:
        with open("/proc/bus/input/devices") as f:
            for line in f:
                if line.startswith("N: Name="):
                    block = {"name": line.split("=", 1)[1].strip().strip('"')}
                elif line.startswith("H: Handlers=") and block.get("name") == name:
                    for h in line.split("=", 1)[1].split():
                        if h.startswith("event"):
                            return "/dev/input/" + h
    except OSError:
        return None
    return None


def find_camera():
    vid, pid = CONF["CAMERA_ID"].split(":")
    for d in glob.glob("/sys/bus/usb/devices/*"):
        if rd(d + "/idVendor") == vid and rd(d + "/idProduct") == pid:
            return d
    return None


def _iter_user_sessions():
    for bus in glob.glob("/run/user/*/bus"):
        uid = int(bus.split("/")[3])
        if uid < 1000:
            continue
        user = subprocess.run(["id", "-nu", str(uid)], capture_output=True,
                              text=True).stdout.strip()
        if user:
            yield user, bus


SESSION_ENV_KEYS = ("WAYLAND_DISPLAY", "DISPLAY", "XAUTHORITY", "HYPRLAND_INSTANCE_SIGNATURE")


def _parse_environ(text):
    env = {}
    for line in (text or "").splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k in SESSION_ENV_KEYS and v and k not in env:
            env[k] = v
    return env


def _get_session_env(user, bus):
    xdg = os.path.dirname(bus)
    uid_part = os.path.basename(xdg)
    env = {}
    try:
        r = subprocess.run(
            ["runuser", "-u", user, "--", "env",
             f"XDG_RUNTIME_DIR={xdg}", f"DBUS_SESSION_BUS_ADDRESS=unix:path={bus}",
             "LC_ALL=C", "systemctl", "--user", "show-environment"],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode == 0:
            env.update(_parse_environ(r.stdout))
    except (OSError, subprocess.SubprocessError):
        pass

    if len(env) < len(SESSION_ENV_KEYS):
        for p in sorted(glob.glob("/proc/[0-9]*/environ")):
            try:
                if str(os.stat(p).st_uid) != uid_part:
                    continue
                with open(p, "rb") as f:
                    raw = f.read()
            except OSError:
                continue
            entries = [e.decode("utf-8", "ignore") for e in raw.split(b"\0")]
            for k, v in _parse_environ("\n".join(entries)).items():
                env.setdefault(k, v)
            if len(env) == len(SESSION_ENV_KEYS):
                break
    return env


def _run_in_session(user, bus, argv):
    env = {
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={bus}",
        "XDG_RUNTIME_DIR": os.path.dirname(bus),
    }
    env.update(_get_session_env(user, bus))
    return subprocess.run(
        ["runuser", "-u", user, "--", "env",
         *(f"{k}={v}" for k, v in env.items()), *argv],
        capture_output=True, text=True, timeout=5,
    )


def emit_osd(icon, text):
    try:
        with open(OSD_TRIGGER_PATH, "w") as f:
            f.write(f"{icon}\t{text}\t{time.time_ns()}\n")
        os.chmod(OSD_TRIGGER_PATH, 0o644)
    except OSError as e:
        log("emit_osd failed:", e)


def _get_session_desktop(user, bus):
    uid_part = bus.split("/")[3]
    for p in glob.glob(f"/proc/[0-9]*/environ"):
        try:
            st = os.stat(p)
            if str(st.st_uid) != uid_part:
                continue
            raw = open(p, "rb").read()
            if b"XDG_CURRENT_DESKTOP=" in raw:
                for entry in raw.split(b"\0"):
                    if entry.startswith(b"XDG_CURRENT_DESKTOP="):
                        return entry.split(b"=", 1)[1].decode("utf-8", "ignore")
        except OSError:
            continue
    return ""


def _send_notify_non_gnome(text, icon):
    if not shutil.which("notify-send"):
        return
    for user, bus in _iter_user_sessions():
        desktop = _get_session_desktop(user, bus).upper()
        if "GNOME" in desktop:
            continue
        try:
            _run_in_session(user, bus, [
                "notify-send", "-a", "HONOR MagicBook", "-i", icon,
                "-h", "string:x-canonical-private-synchronous:honor-dra",
                "--", text,
            ])
        except Exception as e:
            log("notify-send failed:", e)


def notify(text, icon):
    emit_osd(icon, text)
    if __name__ == "__main__":
        _send_notify_non_gnome(text, icon)


def toggle_camera():
    cam = find_camera()
    if not cam:
        log("camera not found")
        return
    on = rd(cam + "/authorized") == "1"
    wr(cam + "/authorized", 0 if on else 1)
    log("camera", "disabled" if on else "enabled")
    notify("Камера выключена" if on else "Камера включена",
           "camera-disabled-symbolic" if on else "camera-photo-symbolic")


def _osd_rate_label(rate):
    hz = round(rate)
    lang = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    return f"Экран: {hz} Гц" if lang.startswith("ru") else f"Display: {hz} Hz"


def select_next_mode(candidates, cur_id):
    """Given [(mode_id, rate), ...] sorted by rate, return the next mode after cur_id."""
    if len(candidates) < 2:
        return None
    idx = next((i for i, (mid, _) in enumerate(candidates) if mid == cur_id), 0)
    return candidates[(idx + 1) % len(candidates)]


def _toggle_rate_mutter(dry_run=False):
    from gi.repository import Gio, GLib

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    state = bus.call_sync(
        "org.gnome.Mutter.DisplayConfig",
        "/org/gnome/Mutter/DisplayConfig",
        "org.gnome.Mutter.DisplayConfig",
        "GetCurrentState",
        None,
        None,
        Gio.DBusCallFlags.NONE,
        -1,
        None,
    )
    serial, monitors, logical_monitors, _props = state.unpack()
    if not monitors:
        return False

    current_modes = {}
    target_monitor = None
    for mon in monitors:
        conn = mon[0][0]
        for m in mon[1]:
            if m[6].get("is-current"):
                current_modes[conn] = m[0]
                break
        if target_monitor is None or (conn.startswith("eDP") and not target_monitor[0][0].startswith("eDP")):
            target_monitor = mon

    target_conn = target_monitor[0][0]
    cur_mode = next((m for m in target_monitor[1] if m[6].get("is-current")), None)
    if not cur_mode:
        return False

    cur_id, cur_w, cur_h, cur_rate, _, _, cur_props = cur_mode
    want_vrr = cur_props.get("refresh-rate-mode") == "variable"

    def _collect(match_vrr):
        by_hz = {}
        for m in target_monitor[1]:
            m_id, w, h, rate, _, _, m_props = m
            if (w, h) != (cur_w, cur_h):
                continue
            is_vrr = m_props.get("refresh-rate-mode") == "variable"
            if match_vrr is not None and is_vrr != match_vrr:
                continue
            hz = round(rate)
            if hz not in by_hz or m_id == cur_id:
                by_hz[hz] = (m_id, rate)
        return sorted(by_hz.values(), key=lambda x: x[1])

    candidates = _collect(want_vrr)
    if len(candidates) < 2:
        candidates = _collect(None)
    picked = select_next_mode(candidates, cur_id)
    if not picked:
        log("refresh-rate: single mode only on", target_conn)
        return True
    next_id, next_rate = picked

    new_lm = []
    for x, y, scale, transform, primary, mon_list, _lm_props in logical_monitors:
        m_entries = []
        for conn, _vendor, _product, _mon_serial in mon_list:
            mid = next_id if conn == target_conn else current_modes.get(conn)
            if mid:
                m_entries.append((conn, mid, {}))
        new_lm.append((x, y, scale, transform, primary, m_entries))

    params = GLib.Variant(
        "(uua(iiduba(ssa{sv}))a{sv})",
        (serial, 1, new_lm, {}),
    )
    if dry_run:
        print(f"backend=mutter connector={target_conn} current={cur_id} ({cur_rate:.2f} Hz)")
        print("candidates:", [(mid, round(r, 2)) for mid, r in candidates])
        print(f"next={next_id} ({next_rate:.2f} Hz)")
        print("variant:", params.print_(True))
        return True

    bus.call_sync(
        "org.gnome.Mutter.DisplayConfig",
        "/org/gnome/Mutter/DisplayConfig",
        "org.gnome.Mutter.DisplayConfig",
        "ApplyMonitorsConfig",
        params,
        None,
        Gio.DBusCallFlags.NONE,
        -1,
        None,
    )
    print(f"OSD\tvideo-display-symbolic\t{_osd_rate_label(next_rate)}", flush=True)
    return True


def _pick_output_kscreen(data):
    outputs = [o for o in data.get("outputs", []) if o.get("enabled")]
    if not outputs:
        return None
    for o in outputs:
        if str(o.get("name", "")).startswith("eDP"):
            return o
    return outputs[0]


def _toggle_rate_kscreen(dry_run=False):
    if not shutil.which("kscreen-doctor"):
        return False
    r = subprocess.run(["kscreen-doctor", "-j"], capture_output=True, text=True, timeout=5)
    if r.returncode != 0:
        return False
    data = json.loads(r.stdout)
    out = _pick_output_kscreen(data)
    if not out:
        return False
    cur_id = str(out.get("currentModeId", ""))
    modes = out.get("modes", [])
    cur_mode = next((m for m in modes if str(m.get("id")) == cur_id), None)
    if not cur_mode:
        return False
    cur_size = cur_mode.get("size", {})
    by_hz = {}
    for m in modes:
        if m.get("size") != cur_size:
            continue
        mid = str(m.get("id"))
        rate = float(m.get("refreshRate", 0))
        hz = round(rate)
        if hz not in by_hz or mid == cur_id:
            by_hz[hz] = (mid, rate)
    candidates = sorted(by_hz.values(), key=lambda x: x[1])
    picked = select_next_mode(candidates, cur_id)
    if not picked:
        return True
    next_id, next_rate = picked
    cmd = ["kscreen-doctor", f"output.{out['name']}.mode.{next_id}"]
    if dry_run:
        print(f"backend=kscreen-doctor connector={out['name']} next={next_id} ({next_rate:.2f} Hz) cmd={cmd}")
        return True
    subprocess.run(cmd, check=True, timeout=5)
    print(f"OSD\tvideo-display-symbolic\t{_osd_rate_label(next_rate)}", flush=True)
    return True


def _toggle_rate_wlr_randr(dry_run=False):
    if not shutil.which("wlr-randr"):
        return False
    r = subprocess.run(["wlr-randr", "--json"], capture_output=True, text=True, timeout=5)
    if r.returncode != 0:
        return False
    outputs = [o for o in json.loads(r.stdout) if o.get("enabled")]
    if not outputs:
        return False
    out = next((o for o in outputs if str(o.get("name", "")).startswith("eDP")), outputs[0])
    modes = out.get("modes", [])
    cur_mode = next((m for m in modes if m.get("current")), None)
    if not cur_mode:
        return False
    cw, ch = cur_mode["width"], cur_mode["height"]
    cur_rate = float(cur_mode["refresh"])
    cur_id = f"{cw}x{ch}@{cur_rate:.3f}"
    by_hz = {}
    for m in modes:
        if m["width"] == cw and m["height"] == ch:
            rate = float(m["refresh"])
            mid = f"{cw}x{ch}@{rate:.3f}"
            hz = round(rate)
            if hz not in by_hz or mid == cur_id:
                by_hz[hz] = (mid, rate)
    candidates = sorted(by_hz.values(), key=lambda x: x[1])
    picked = select_next_mode(candidates, cur_id)
    if not picked:
        return True
    next_id, next_rate = picked
    cmd = ["wlr-randr", "--output", out["name"], "--mode", f"{next_id}Hz"]
    if dry_run:
        print(f"backend=wlr-randr connector={out['name']} cmd={cmd}")
        return True
    subprocess.run(cmd, check=True, timeout=5)
    print(f"OSD\tvideo-display-symbolic\t{_osd_rate_label(next_rate)}", flush=True)
    return True


def _toggle_rate_hyprctl(dry_run=False):
    if not shutil.which("hyprctl"):
        return False
    r = subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True, timeout=5)
    if r.returncode != 0:
        return False
    monitors = json.loads(r.stdout)
    if not monitors:
        return False
    mon = next((m for m in monitors if str(m.get("name", "")).startswith("eDP")), monitors[0])
    cw, ch = mon["width"], mon["height"]
    cur_rate = float(mon["refreshRate"])
    cur_id = f"{cw}x{ch}@{round(cur_rate)}"
    by_hz = {}
    for raw in mon.get("availableModes", []):
        m = re.match(r"^(\d+)x(\d+)@([0-9.]+)Hz$", raw)
        if m and int(m.group(1)) == cw and int(m.group(2)) == ch:
            rate = float(m.group(3))
            hz = round(rate)
            by_hz[hz] = (f"{cw}x{ch}@{hz}", rate)
    candidates = sorted(by_hz.values(), key=lambda x: x[1])
    picked = select_next_mode(candidates, cur_id)
    if not picked:
        return True
    next_id, next_rate = picked
    scale = mon.get("scale", 1)
    cmd = ["hyprctl", "keyword", "monitor", f"{mon['name']},{next_id},auto,{scale}"]
    if dry_run:
        print(f"backend=hyprctl connector={mon['name']} cmd={cmd}")
        return True
    subprocess.run(cmd, check=True, timeout=5)
    print(f"OSD\tvideo-display-symbolic\t{_osd_rate_label(next_rate)}", flush=True)
    return True


def _toggle_rate_xrandr(dry_run=False):
    if not shutil.which("xrandr"):
        return False
    r = subprocess.run(["xrandr", "--query"], capture_output=True, text=True, timeout=5)
    if r.returncode != 0:
        return False
    blocks = {}
    cur_name = None
    for line in r.stdout.splitlines():
        m = re.match(r"^(\S+)\s+connected\b", line)
        if m:
            cur_name = m.group(1)
            blocks[cur_name] = []
        elif cur_name and line.startswith(" "):
            blocks[cur_name].append(line)
        elif line and not line.startswith(" "):
            cur_name = None
    if not blocks:
        return False
    name = next((n for n in blocks if n.startswith("eDP")), next(iter(blocks)))
    cur_res = None
    cur_rate = None
    res_rates = {}
    for line in blocks[name]:
        rm = re.match(r"^\s+(\d+x\d+)\s+(.*)$", line)
        if not rm:
            continue
        res = rm.group(1)
        rates = []
        for token in rm.group(2).split():
            tm = re.match(r"^([0-9.]+)(\*?)(\+?)$", token)
            if tm:
                val = float(tm.group(1))
                rates.append(val)
                if tm.group(2) == "*":
                    cur_res = res
                    cur_rate = val
        res_rates[res] = rates
    if not cur_res or cur_rate is None:
        return False
    by_hz = {}
    cur_id = f"{cur_rate:.2f}"
    for val in res_rates.get(cur_res, []):
        hz = round(val)
        mid = f"{val:.2f}"
        if hz not in by_hz or mid == cur_id:
            by_hz[hz] = (mid, val)
    candidates = sorted(by_hz.values(), key=lambda x: x[1])
    picked = select_next_mode(candidates, cur_id)
    if not picked:
        return True
    next_id, next_rate = picked
    cmd = ["xrandr", "--output", name, "--mode", cur_res, "--rate", next_id]
    if dry_run:
        print(f"backend=xrandr connector={name} cmd={cmd}")
        return True
    subprocess.run(cmd, check=True, timeout=5)
    print(f"OSD\tvideo-display-symbolic\t{_osd_rate_label(next_rate)}", flush=True)
    return True


def toggle_refresh_rate_session(dry_run=False):
    for fn in (_toggle_rate_mutter, _toggle_rate_kscreen, _toggle_rate_wlr_randr, _toggle_rate_hyprctl, _toggle_rate_xrandr):
        try:
            if fn(dry_run=dry_run):
                return
        except Exception as e:
            if dry_run:
                print(f"{fn.__name__} unavailable: {e}")
    log("refresh-rate: no supported display backend found")


def toggle_refresh_rate():
    script = os.path.abspath(__file__)
    for user, bus in _iter_user_sessions():
        try:
            r = _run_in_session(user, bus, ["/usr/bin/python3", script, "--toggle-refresh-rate"])
            if r.returncode != 0:
                log("refresh-rate failed:", r.stderr.strip())
                continue
            for line in r.stdout.splitlines():
                if line.startswith("OSD\t"):
                    _, icon, label = line.split("\t", 2)
                    notify(label, icon)
                    break
        except Exception as e:
            log("refresh-rate error:", e)


def key_loop():
    while True:
        dev = find_input("Huawei WMI hotkeys")
        if not dev:
            time.sleep(5)
            continue
        log("keys:", dev)
        try:
            with open(dev, "rb") as f:
                while True:
                    data = f.read(24)
                    if len(data) < 24:
                        break
                    _, _, typ, code, val = struct.unpack("llHHi", data)
                    if typ == EV_KEY and val == 1:
                        if code == KEY_CAMERA_ACCESS_TOGGLE:
                            toggle_camera()
                        elif code == KEY_REFRESH_RATE_TOGGLE:
                            toggle_refresh_rate()
        except OSError as e:
            log("input:", e)
        time.sleep(2)   # device went away (module reload): look again


if __name__ == "__main__":
    if "--toggle-refresh-rate" in sys.argv:
        toggle_refresh_rate_session(dry_run="--dry-run" in sys.argv)
        sys.exit(0)
    load_conf()
    try:
        if not os.path.exists(OSD_TRIGGER_PATH):
            with open(OSD_TRIGGER_PATH, "w") as f:
                f.write("")
        os.chmod(OSD_TRIGGER_PATH, 0o644)
    except OSError as e:
        log("osd init failed:", e)
    threading.Thread(target=backlight_loop, daemon=True).start()
    key_loop()
