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
        def step(ladder, lux):
            lo, hi, _ = HELPER.LADDERS[ladder]
            if lux < lo or lux > hi:
                for idx, (l_lo, l_hi, _) in enumerate(HELPER.LADDERS):
                    if l_lo <= lux <= l_hi:
                        return idx
            return ladder

        ladder = 0
        for lux, exp in [(0, 60), (100, 60), (115, 30), (245, 30), (270, 0)]:
            ladder = step(ladder, lux)
            self.assertEqual(HELPER.LADDERS[ladder][2], exp)
        for lux, exp in [(300, 0), (250, 0), (235, 30), (100, 30), (85, 60), (0, 60)]:
            ladder = step(ladder, lux)
            self.assertEqual(HELPER.LADDERS[ladder][2], exp)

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
        self.orig = (CTL.LED_DIR, CTL.WMI_DIR, CTL.PROFILE_PATH)
        CTL.LED_DIR, CTL.WMI_DIR, CTL.PROFILE_PATH = self.led, self.wmi, self.prof

    def tearDown(self):
        CTL.LED_DIR, CTL.WMI_DIR, CTL.PROFILE_PATH = self.orig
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
        self.assertIsNone(CTL.parse_timeout("abc"))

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
