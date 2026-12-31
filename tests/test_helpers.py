import importlib.machinery
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = load_script("honor_dra_helper", os.path.join(BASE, "helper/honor-dra-helper.py"))
CTL = load_script("magicbook_ctl", os.path.join(BASE, "helper/magicbook-ctl"))


class TestHonorDraHelper(unittest.TestCase):
    def setUp(self):
        self.orig_conf = dict(HELPER.CONF)

    def tearDown(self):
        HELPER.CONF.clear()
        HELPER.CONF.update(self.orig_conf)

    def test_load_conf(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as tf:
            tf.write("# comment\nINTERVAL = 2.5 # inline\nSTOP_TIMEOUT = 60\nUNKNOWN = 1\n")
            p = tf.name
        try:
            HELPER.load_conf(p)
            self.assertEqual(HELPER.CONF["INTERVAL"], 2.5)
            self.assertEqual(HELPER.CONF["STOP_TIMEOUT"], 60)
            self.assertNotIn("UNKNOWN", HELPER.CONF)
        finally:
            os.unlink(p)

    def test_ladders_hysteresis(self):
        ladder = 0
        for lux, exp in [(0, 60), (100, 60), (115, 30), (245, 30), (270, 0)]:
            ladder = HELPER.select_ladder_step(ladder, lux)
            self.assertEqual(HELPER.LADDERS[ladder][2], exp)
        for lux, exp in [(300, 0), (250, 0), (235, 30), (100, 30), (85, 60), (0, 60)]:
            ladder = HELPER.select_ladder_step(ladder, lux)
            self.assertEqual(HELPER.LADDERS[ladder][2], exp)
        self.assertEqual(HELPER.select_ladder_step(0, 105), 0)
        self.assertEqual(HELPER.select_ladder_step(1, 95), 1)

    def test_parse_environ(self):
        text = (
            "WAYLAND_DISPLAY=wayland-1\n"
            "DISPLAY=:0\n"
            "PATH=/usr/bin\n"
            "XAUTHORITY=/run/user/1000/xauth=abc\n"
            "WAYLAND_DISPLAY=wayland-2\n"
            "EMPTY=\n"
            "NOEQUALS\n"
        )
        env = HELPER._parse_environ(text)
        self.assertEqual(env, {
            "WAYLAND_DISPLAY": "wayland-1",
            "DISPLAY": ":0",
            "XAUTHORITY": "/run/user/1000/xauth=abc",
        })
        self.assertEqual(HELPER._parse_environ(None), {})

    def test_get_session_env_and_run_in_session(self):
        fake_ok = mock.Mock(returncode=0, stdout=(
            "WAYLAND_DISPLAY=wayland-1\nDISPLAY=:0\n"
            "XAUTHORITY=/run/user/1000/xauth\nHYPRLAND_INSTANCE_SIGNATURE=abc\n"
        ))
        with mock.patch.object(HELPER.subprocess, "run", return_value=fake_ok) as run_m:
            env = HELPER._get_session_env("denis", "/run/user/1000/bus")
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-1")
        self.assertEqual(env["DISPLAY"], ":0")
        self.assertIn("XDG_RUNTIME_DIR=/run/user/1000", run_m.call_args.args[0])

        fake_run = mock.Mock(returncode=0, stdout="ok", stderr="")
        with mock.patch.object(HELPER, "_get_session_env", return_value={"WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"}), \
             mock.patch.object(HELPER.subprocess, "run", return_value=fake_run) as run_m:
            HELPER._run_in_session("denis", "/run/user/1000/bus", ["notify-send", "hi"])
        argv = run_m.call_args.args[0]
        self.assertIn("WAYLAND_DISPLAY=wayland-1", argv)
        self.assertIn("DISPLAY=:0", argv)
        self.assertIn("DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus", argv)
        self.assertEqual(argv[-2:], ["notify-send", "hi"])

    def test_select_next_mode(self):
        cands = [("m60", 60.0), ("m120", 120.0), ("m165", 165.0)]
        self.assertEqual(HELPER.select_next_mode(cands, "m60"), ("m120", 120.0))
        self.assertEqual(HELPER.select_next_mode(cands, "m165"), ("m60", 60.0))
        self.assertIsNone(HELPER.select_next_mode([("m60", 60.0)], "m60"))

    def test_pick_output_kscreen(self):
        data = {
            "outputs": [
                {"name": "HDMI-A-1", "enabled": True},
                {"name": "eDP-1", "enabled": True},
                {"name": "eDP-2", "enabled": False},
            ]
        }
        self.assertEqual(HELPER._pick_output_kscreen(data)["name"], "eDP-1")

    def test_kscreen_dry_run(self):
        sample = json.dumps({
            "outputs": [{
                "name": "eDP-1",
                "enabled": True,
                "currentModeId": "2",
                "modes": [
                    {"id": "1", "size": {"width": 3072, "height": 1920}, "refreshRate": 60.0},
                    {"id": "2", "size": {"width": 3072, "height": 1920}, "refreshRate": 120.0},
                    {"id": "3", "size": {"width": 3072, "height": 1920}, "refreshRate": 165.0},
                ],
            }]
        })
        fake_res = mock.Mock(returncode=0, stdout=sample)
        buf = io.StringIO()
        with mock.patch.object(HELPER.shutil, "which", return_value="/usr/bin/kscreen-doctor"), \
             mock.patch.object(HELPER.subprocess, "run", return_value=fake_res), \
             redirect_stdout(buf):
            self.assertTrue(HELPER._toggle_rate_kscreen(dry_run=True))
        self.assertIn("output.eDP-1.mode.3", buf.getvalue())

    def test_wlr_and_xrandr_dry_run(self):
        wlr_sample = json.dumps([{
            "name": "eDP-1",
            "enabled": True,
            "modes": [
                {"width": 3072, "height": 1920, "refresh": 60.0, "current": True},
                {"width": 3072, "height": 1920, "refresh": 120.0, "current": False},
            ],
        }])
        buf = io.StringIO()
        with mock.patch.object(HELPER.shutil, "which", return_value="/usr/bin/wlr-randr"), \
             mock.patch.object(HELPER.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=wlr_sample)), \
             redirect_stdout(buf):
            self.assertTrue(HELPER._toggle_rate_wlr_randr(dry_run=True))
        self.assertIn("3072x1920@120.000Hz", buf.getvalue())

        xrandr_sample = (
            "eDP-1 connected primary 3072x1920+0+0\n"
            "   3072x1920     60.00 +  120.00*  165.00\n"
        )
        buf = io.StringIO()
        with mock.patch.object(HELPER.shutil, "which", return_value="/usr/bin/xrandr"), \
             mock.patch.object(HELPER.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=xrandr_sample)), \
             redirect_stdout(buf):
            self.assertTrue(HELPER._toggle_rate_xrandr(dry_run=True))
        self.assertIn("165.00", buf.getvalue())


class TestMagicBookCtl(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = self.td.name
        self.led = os.path.join(self.root, "led")
        self.wmi = os.path.join(self.root, "wmi")
        self.prof = os.path.join(self.root, "platform_profile")
        os.makedirs(self.led)
        os.makedirs(self.wmi)
        self._write(os.path.join(self.led, "brightness"), "1\n")
        self._write(os.path.join(self.led, "max_brightness"), "2\n")
        self._write(os.path.join(self.led, "auto_mode"), "0\n")
        self._write(os.path.join(self.led, "stop_timeout"), "30s\n")
        self._write(os.path.join(self.wmi, "fn_lock_state"), "0\n")
        self._write(os.path.join(self.wmi, "charge_control_thresholds"), "40 70\n")
        self._write(self.prof, "balanced\n")
        self._write(os.path.join(self.root, "platform_profile_choices"), "balanced performance\n")
        self.orig = (CTL.LED_DIR, CTL.WMI_DIR, CTL.PROFILE_PATH, CTL.PROFILE_CHOICES_PATH)
        CTL.LED_DIR, CTL.WMI_DIR, CTL.PROFILE_PATH = self.led, self.wmi, self.prof
        CTL.PROFILE_CHOICES_PATH = os.path.join(self.root, "platform_profile_choices")

    def tearDown(self):
        CTL.LED_DIR, CTL.WMI_DIR, CTL.PROFILE_PATH, CTL.PROFILE_CHOICES_PATH = self.orig
        self.td.cleanup()

    def _write(self, path, text):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def _read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read().strip()

    def test_parse_timeout(self):
        self.assertEqual(CTL.parse_timeout("0"), 0)
        self.assertEqual(CTL.parse_timeout("15s"), 15)
        self.assertEqual(CTL.parse_timeout("2m"), 120)
        self.assertEqual(CTL.parse_timeout("18h"), 64800)
        self.assertIsNone(CTL.parse_timeout("1d"))
        self.assertIsNone(CTL.parse_timeout("abc"))
        self.assertIsNone(CTL.parse_timeout("15s junk"))
        with mock.patch.object(CTL.sys, "exit", side_effect=SystemExit(1)):
            with self.assertRaises(SystemExit):
                CTL.cmd_timeout("19h")
            with self.assertRaises(SystemExit):
                CTL.cmd_timeout("1d")
        CTL.cmd_timeout("1092m")
        self.assertEqual(self._read(os.path.join(self.led, "stop_timeout")), "65520")

    def test_parse_ppd_list_and_profile_status(self):
        sample = (
            "power-saver:\n"
            "\tDriver:     none\n"
            "* balanced:\n"
            "\tDriver:     intel_pstate\n"
            "  performance:\n"
            "\tDriver:     intel_pstate\n"
            "power-saver:\n"
            "note: something else\n"
        )
        self.assertEqual(CTL.parse_ppd_list(sample), ["power-saver", "balanced", "performance"])
        self.assertEqual(CTL.parse_ppd_list(""), [])
        self.assertEqual(CTL.parse_ppd_list(None), [])

        orig_choices_path = CTL.PROFILE_CHOICES_PATH
        CTL.PROFILE_CHOICES_PATH = os.path.join(self.root, "platform_profile_choices")
        self._write(CTL.PROFILE_CHOICES_PATH, "balanced performance\n")
        try:
            with mock.patch.object(CTL.shutil, "which", return_value=None):
                st = CTL.read_profile_status()
            self.assertEqual(st, {"current": "balanced", "choices": ["balanced", "performance"]})

            ppd_responses = {
                ("get",): mock.Mock(returncode=0, stdout="power-saver\n", stderr=""),
                ("list",): mock.Mock(returncode=0, stdout=sample, stderr=""),
            }
            with mock.patch.object(CTL.shutil, "which", return_value="/usr/bin/powerprofilesctl"), \
                 mock.patch.object(CTL, "run_ppd", side_effect=lambda a: ppd_responses.get(tuple(a))):
                st = CTL.read_profile_status()
            self.assertEqual(st["current"], "power-saver")
            self.assertEqual(st["choices"], ["power-saver", "balanced", "performance"])

            calls = []
            def fake_ppd(args):
                calls.append(list(args))
                if args[0] == "list":
                    return mock.Mock(returncode=0, stdout=sample, stderr="")
                if args[0] == "set" and args[1] == "power-saver":
                    return mock.Mock(returncode=1, stdout="", stderr="dbus error")
                return mock.Mock(returncode=0, stdout="", stderr="")

            with mock.patch.object(CTL.shutil, "which", return_value="/usr/bin/powerprofilesctl"), \
                 mock.patch.object(CTL, "run_ppd", side_effect=fake_ppd):
                CTL.cmd_profile("balanced")
                with self.assertRaises(SystemExit):
                    CTL.cmd_profile("power-saver")
            self.assertEqual(self._read(self.prof), "balanced")
            self.assertIn(["set", "balanced"], calls)
        finally:
            CTL.PROFILE_CHOICES_PATH = orig_choices_path

    def test_battery_fallback(self):
        bat_dir = os.path.join(self.root, "BAT0")
        os.makedirs(bat_dir)
        self._write(os.path.join(bat_dir, "charge_control_start_threshold"), "40\n")
        self._write(os.path.join(bat_dir, "charge_control_end_threshold"), "70\n")
        os.unlink(f"{self.wmi}/charge_control_thresholds")

        self.assertEqual(CTL.read_battery_thresholds(bat_dir), {"start": 40, "end": 70})
        CTL.write_battery_thresholds(60, 80, bat_dir=bat_dir)
        self.assertEqual(CTL.read_battery_thresholds(bat_dir), {"start": 60, "end": 80})
        # start >= current end (80): end must be raised before writing start
        order = []
        orig_wr = CTL.wr
        def tracking_wr(path, value):
            order.append(os.path.basename(path))
            orig_wr(path, value)
        with mock.patch.object(CTL, "wr", side_effect=tracking_wr):
            CTL.write_battery_thresholds(85, 95, bat_dir=bat_dir)
        self.assertEqual(order, ["charge_control_end_threshold", "charge_control_start_threshold"])
        self.assertEqual(CTL.read_battery_thresholds(bat_dir), {"start": 85, "end": 95})

        self._write(f"{self.wmi}/charge_control_thresholds", "30 60\n")
        self.assertEqual(CTL.read_battery_thresholds(bat_dir), {"start": 30, "end": 60})

    def test_battery_hwmon_telemetry(self):
        hwmon = os.path.join(self.root, "hwmon0")
        bat_dir = os.path.join(self.root, "BAT0")
        os.makedirs(hwmon)
        os.makedirs(bat_dir)
        self._write(os.path.join(hwmon, "name"), "huawei_wmi\n")
        self._write(os.path.join(hwmon, "temp1_input"), "28000\n")
        for i, value in enumerate((4246, 4245, 4246, 4245)):
            self._write(os.path.join(hwmon, f"in{i}_input"), f"{value}\n")

        with mock.patch.object(CTL.glob, "glob", side_effect=lambda p: [hwmon] if p == "/sys/class/hwmon/hwmon*" else []), \
             mock.patch.object(CTL, "find_battery_dir", return_value=bat_dir), \
             mock.patch.object(CTL, "probe_display", return_value=None), \
             mock.patch.object(CTL, "find_camera_auth", return_value=None), \
             mock.patch.object(CTL, "find_easyeffects", return_value=None):
            st = CTL.collect_status()

        self.assertEqual(st["battery"]["temp_c"], 28)
        self.assertEqual(st["battery"]["cell_voltages_mv"], [4246, 4245, 4246, 4245])
        buf = io.StringIO()
        with redirect_stdout(buf):
            CTL.print_status_human(st)
        self.assertIn("temp=28C cells=4246/4245/4246/4245mV", buf.getvalue())

        os.unlink(os.path.join(hwmon, "in2_input"))
        with mock.patch.object(CTL.glob, "glob", side_effect=lambda p: [hwmon] if p == "/sys/class/hwmon/hwmon*" else []), \
             mock.patch.object(CTL, "find_battery_dir", return_value=bat_dir), \
             mock.patch.object(CTL, "probe_display", return_value=None), \
             mock.patch.object(CTL, "find_camera_auth", return_value=None), \
             mock.patch.object(CTL, "find_easyeffects", return_value=None):
            partial = CTL.collect_status()
        self.assertEqual(partial["battery"]["temp_c"], 28)
        self.assertIsNone(partial["battery"]["cell_voltages_mv"])

    def test_battery_hwmon_old_driver_fallback(self):
        hwmon = os.path.join(self.root, "hwmon0")
        bat_dir = os.path.join(self.root, "BAT0")
        os.makedirs(hwmon)
        os.makedirs(bat_dir)
        self._write(os.path.join(hwmon, "name"), "acpitz\n")

        with mock.patch.object(CTL.glob, "glob", side_effect=lambda p: [hwmon] if p == "/sys/class/hwmon/hwmon*" else []), \
             mock.patch.object(CTL, "find_battery_dir", return_value=bat_dir), \
             mock.patch.object(CTL, "probe_display", return_value=None), \
             mock.patch.object(CTL, "find_camera_auth", return_value=None), \
             mock.patch.object(CTL, "find_easyeffects", return_value=None):
            st = CTL.collect_status()

        self.assertIsNone(st["battery"]["temp_c"])
        self.assertIsNone(st["battery"]["cell_voltages_mv"])
        encoded = json.dumps(st)
        self.assertIn('"temp_c": null', encoded)
        buf = io.StringIO()
        with redirect_stdout(buf):
            CTL.print_status_human(st)
        self.assertNotIn("cells=", buf.getvalue())

    def test_commands_on_mock_sysfs(self):
        CTL.cmd_kbd("high")
        self.assertEqual(self._read(os.path.join(self.led, "brightness")), "2")
        CTL.cmd_kbd("auto")
        self.assertEqual(self._read(os.path.join(self.led, "auto_mode")), "1")
        CTL.cmd_timeout("1m")
        self.assertEqual(self._read(os.path.join(self.led, "stop_timeout")), "60")
        CTL.cmd_fnlock("toggle")
        self.assertEqual(self._read(os.path.join(self.wmi, "fn_lock_state")), "1")
        CTL.cmd_battery(["office"])
        self.assertEqual(self._read(os.path.join(self.wmi, "charge_control_thresholds")), "70 90")
        CTL.cmd_battery(["50", "85"])
        self.assertEqual(self._read(os.path.join(self.wmi, "charge_control_thresholds")), "50 85")
        with mock.patch.object(CTL.shutil, "which", return_value=None):
            CTL.cmd_profile("performance")
        self.assertEqual(self._read(self.prof), "performance")

    def test_status_json_shape(self):
        with mock.patch.object(CTL, "probe_display", return_value=None), \
             mock.patch.object(CTL, "find_camera_auth", return_value=None), \
             mock.patch.object(CTL, "find_easyeffects", return_value=None):
            st = CTL.collect_status()
        encoded = json.dumps(st)
        parsed = json.loads(encoded)
        self.assertEqual(parsed["kbd"]["mode"], "low")
        self.assertEqual(parsed["kbd"]["timeout_sec"], 30)
        self.assertEqual(parsed["battery"]["thresholds"], {"start": 40, "end": 70})


class TestKdePlasmoidStructure(unittest.TestCase):
    def test_metadata_and_qml(self):
        meta_path = os.path.join(BASE, "kde-plasmoid/org.mfthesun.magicbook/metadata.json")
        qml_path = os.path.join(BASE, "kde-plasmoid/org.mfthesun.magicbook/contents/ui/main.qml")
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual(meta["KPackageStructure"], "Plasma/Applet")
        self.assertEqual(meta["X-Plasma-API-Minimum-Version"], "6.0")
        self.assertEqual(meta["KPlugin"]["Id"], "org.mfthesun.magicbook")

        with open(qml_path, encoding="utf-8") as f:
            qml = f.read()
        self.assertIn("PlasmoidItem", qml)
        self.assertIn("magicbook-ctl", qml)
        self.assertEqual(qml.count("{"), qml.count("}"), "unbalanced braces in main.qml")
        self.assertEqual(qml.count("("), qml.count(")"), "unbalanced parens in main.qml")


if __name__ == "__main__":
    unittest.main(verbosity=2)
