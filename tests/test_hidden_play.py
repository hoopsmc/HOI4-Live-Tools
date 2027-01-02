"""Hidden play from end to end, with the stand-in program of inproc/windows instead of the game.

Build it with `cargo build --manifest-path inproc/windows/Cargo.toml --features standin`. Without it these tests are
skipped. The stand-in runs on a hidden desktop and ends with each test.
"""

import functools
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from hoi4_live import config, platform
from hoi4_live.hidden import backend, folder, game as game_module, layout
from hoi4_live.hidden.host import HiddenError, Pipe
from hoi4_live.session import Session
from hoi4_live.tools import dispatch

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(os.environ.get("HOI4_LIVE_STANDIN") or ROOT / "inproc" / "windows" / "target" / "debug")
PROGRAM = "hoi4-live-standin.exe"
MODULE = BUILD / "xinput1_3.dll"


def standin_layout():
    env = dict(os.environ, PATH=str(BUILD) + os.pathsep + os.environ["PATH"])
    lines = subprocess.run([str(BUILD / PROGRAM), "--layout"], env=env, stdout=subprocess.PIPE, check=True,
                           creationflags=0x08000000).stdout.decode().split()
    numbers = dict(line.split("=") for line in lines)
    return layout.Layout({"sha256": "0" * 64, "game_version": "stand-in",
                          "addresses": {k: numbers[k] for k in layout.ADDRESSES},
                          "offsets": {k: numbers[k] for k in layout.OFFSETS}})


def made_up_game(where):
    """A folder that looks like an installation. The name has a space and letters outside ASCII."""
    game = where / "Spiele für Zoë" / "Hearts of Iron IV"
    for name in ("common", "interface", "dlc"):
        (game / name).mkdir(parents=True)
        (game / name / "a.txt").write_text("untouched", encoding="utf-8")
    (game / PROGRAM).write_bytes((BUILD / PROGRAM).read_bytes())
    (game / "winmm.dll").write_bytes(b"not a library")
    (game / "launcher-settings.json").write_text(json.dumps(
        {"gameDataPath": "%USER_DOCUMENTS%/x", "rawVersion": "1.20.3", "version": "Standin v1.20.3"}), encoding="utf-8")
    return game


def listing(where):
    return {str(p.relative_to(where)): (p.stat().st_size, p.stat().st_mtime_ns) for p in where.rglob("*")}


@unittest.skipUnless(sys.platform == "win32" and (BUILD / PROGRAM).is_file() and MODULE.is_file(), "no stand-in built")
class WithStandin(unittest.TestCase):
    mode = "test"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hidden play ä ")
        self.addCleanup(self.temp.cleanup)
        self.where = Path(self.temp.name)
        self.game_dir = made_up_game(self.where)
        # A broken extender would stop the start, and this one is no library.
        os.remove(self.game_dir / "winmm.dll")
        self.user = self.where / "Dokumente"
        (self.user / "save games").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"HOI4_LIVE_CONFIG": str(self.where / "none.json")}):
            self.cfg = config.load(overrides={
                "game_dir": str(self.game_dir), "user_dir": str(self.user), "artifacts_dir": str(self.where / "artifacts"),
                "mode": self.mode, "lock": {"path": str(self.where / "desktop.lock")},
                "hidden": {"folder": str(self.where / "hidden"), "size": [1280, 720], "memory_to_start_gb": 0.5,
                           "memory_floor_gb": 0.2}})
        self.session = Session(self.cfg)
        self.addCleanup(platform.set_backend, None)
        self.addCleanup(self.session.shutdown)
        make = functools.partial(game_module.HiddenGame, module=MODULE, layout=standin_layout(), program=PROGRAM)
        patch = mock.patch.object(backend, "HiddenGame", make)
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, tool, refused=False, **args):
        out = dispatch.call(self.session, tool, args)
        text = out["content"][0]["text"]
        self.assertEqual(bool(out.get("isError")), refused, f"{tool}: {text} {out.get('structuredContent')}")
        return dict(out.get("structuredContent") or {}, _text=text, _pictures=[c for c in out["content"]
                                                                               if c["type"] == "image"])

    @property
    def game(self):
        return self.session.hidden


class WholeWay(WithStandin):
    def test_campaign_from_start_to_end_through_the_tools(self):
        before = listing(self.game_dir)
        started = self.call("hoi4_launch", mods=[])
        self.assertTrue(started["hidden"])
        self.assertEqual(started["screen"], "main_menu")
        pid, run = started["pid"], self.game.folder.path
        begun = self.call("hoi4_new_game", country="Redland", bookmark="1936")
        self.assertEqual(begun["date"], "1936.1.1.12")
        self.assertEqual(self.game.clock()["player"], "RED")
        status = self.call("hoi4_status")
        self.assertEqual((status["screen"], status["date"], status["pause_hint"]), ("map", "1936.1.1.12", "paused"))
        self.assertEqual(self.call("hoi4_time", action="speed", speed=5)["speed"], 5)
        ran = self.call("hoi4_time", action="step", days=10)
        self.assertEqual((ran["end"], ran["elapsed_hours"]), ("1936.1.11.12", 240))
        fired = self.call("hoi4_fire_event", event="test.1", wait_s=0)
        self.assertEqual(fired["popups"][0]["title"], "An event test.1")
        self.assertEqual(fired["popups"][0]["text"], "Something happened.")
        answered = self.call("hoi4_popups", action="answer", option_text="Bad")
        self.assertTrue(answered["closed"])
        self.assertEqual(answered["chosen_text"], "Bad")
        self.assertIn("topbar/menu_button", [c["path"] for c in self.call("hoi4_ui_inspect", window="topbar")["controls"]])
        saved = self.call("hoi4_save", name="probe")
        self.assertEqual((saved["date"], saved["player"]), ("1936.1.11.12", "RED"))
        self.call("hoi4_time", action="step", days=3)
        loaded = self.call("hoi4_load", save="hoi4live_probe")
        self.assertEqual((loaded["date_on_screen"], loaded["player_in_game"]), ("1936.1.11.12", "RED"))
        self.assertTrue(loaded["load_seen_to_begin"])
        self.assertEqual(self.call("hoi4_time", action="step", days=10)["end"], "1936.1.21.12")
        shot = self.call("hoi4_screenshot")
        self.assertEqual(shot["client_size"], [1280, 720])
        self.assertEqual(self.session.grab()[5, 5].tolist(), [192, 128, 64])
        self.assertIn("standin", self.call("hoi4_logs", since="all")["_text"] + str(self.call("hoi4_logs", tail=5)))
        ended = self.call("hoi4_shutdown", confirm=True)
        self.assertEqual(ended["by"], "menu")
        self.assertFalse(run.exists())
        self.assertFalse(platform.current().pid_alive(pid))
        self.assertEqual(listing(self.game_dir), before)
        self.assertTrue((self.where / "hidden" / "saves" / "hoi4live_probe.hoi4").is_file())
        self.assertEqual(self.session.cfg.user_dir, str(self.user))


class CampaignMode(WithStandin):
    mode = "play"

    def test_clock_save_and_load_work_without_the_console(self):
        self.call("hoi4_launch", mods=[], country="BLU")
        self.call("hoi4_console", refused=True, commands=["event test.1"])
        with self.assertRaises(HiddenError) as refused:
            self.game.console("event test.1")
        self.assertEqual(refused.exception.code, "test_mode_required")
        # The module refuses it too, whatever the server believes.
        self.game.test = True
        with self.assertRaises(HiddenError) as refused:
            self.game.console("event test.1")
        self.assertEqual(refused.exception.code, "test_mode_required")
        self.game.test = False
        self.assertEqual(self.call("hoi4_time", action="step", days=10)["end"], "1936.1.11.12")
        saved = self.call("hoi4_save", name="menu_way")
        self.assertEqual(saved["method"], "menu")
        self.assertTrue(saved["path"].endswith("hoi4live_menu_way.hoi4"))
        self.assertEqual(self.call("hoi4_load", save="hoi4live_menu_way")["date_on_screen"], "1936.1.11.12")


if __name__ == "__main__":
    unittest.main()
