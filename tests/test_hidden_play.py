"""Hidden play from end to end, with the stand-in program of inproc/windows instead of the game.

Build it with `cargo build --manifest-path inproc/windows/Cargo.toml --features standin`. Without it these tests are
skipped. The stand-in runs on a hidden desktop and ends with each test.
"""

import contextlib
import functools
import json
import os
import re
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


class PersonalSaves(WithStandin):
    def write(self, days):
        """The person's own game writes its save, `days` after the start."""
        mine, kept = self.user / "save games" / "mine.hoi4", self.where / "hidden" / "saves" / "hoi4live_probe.hoi4"
        words = kept.read_text(encoding="utf-8")
        hour = int(re.search(r"(?m)^standin=(\d+)", words).group(1))
        words = words.replace(f"standin={hour}", f"standin={hour + 24 * days}")
        mine.write_text(words.replace("1936.1.1.12", f"1936.1.{1 + days}.12"), encoding="utf-8")
        return listing(mine.parent)

    def load(self, save="mine"):
        loaded = self.call("hoi4_load", save=save)
        return loaded["date_on_screen"], loaded["save_folder"]

    def test_the_newest_save_is_loaded_and_the_persons_files_stay(self):
        own, kept = self.user / "save games", self.where / "hidden" / "saves"
        self.call("hoi4_launch", mods=[], country="RED")
        self.call("hoi4_save", name="probe")
        self.call("hoi4_shutdown", confirm=True)
        before = self.write(5)
        self.call("hoi4_launch", mods=[])
        self.assertEqual(self.load(), ("1936.1.6.12", str(own)))
        self.assertEqual(listing(own), before)
        before = self.write(10)                         # again, while the same hidden game runs
        self.assertEqual(self.load(), ("1936.1.11.12", str(own)))
        self.call("hoi4_shutdown", confirm=True)
        self.assertEqual(listing(own), before)
        self.assertEqual([p.name for p in kept.iterdir()], ["hoi4live_probe.hoi4"])     # a loaded copy is not kept
        self.write(15)
        os.utime(kept / "hoi4live_probe.hoi4", (1, 1))
        (own / "hoi4live_probe.hoi4").write_bytes((own / "mine.hoi4").read_bytes())
        before = listing(own)
        self.call("hoi4_launch", mods=[])
        self.assertEqual(self.load(), ("1936.1.16.12", str(own)))
        self.assertEqual(self.load("hoi4live_probe"), ("1936.1.16.12", str(own)))        # newer than the kept one
        rows = {row["name"]: row["folder"] for row in self.call("hoi4_status")["recent_saves"]}
        self.assertEqual(rows, {"mine": str(own), "hoi4live_probe": str(own)})
        self.call("hoi4_time", action="step", days=1)
        self.call("hoi4_save", name="probe")                        # now this game wrote the copied name
        self.call("hoi4_shutdown", confirm=True)
        self.assertEqual(listing(own), before)
        self.assertIn(b"1936.1.17.12", (kept / "hoi4live_probe.hoi4").read_bytes())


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


class Refusals(WithStandin):
    """What the module refuses by itself, asked on its pipe without the server's own checks."""
    mode = "play"

    def start(self, *arguments):
        self.game_ = self.session_game(arguments)
        return self.game_

    def session_game(self, arguments):
        game = backend.HiddenGame(self.session.cfg, False)
        game.start(list(arguments), [], "BLU")
        self.addCleanup(game._end)
        game.ready(60)
        end = time.monotonic() + 30
        while game.info()["state"] in ("starting", "menu") and time.monotonic() < end:
            time.sleep(0.2)
        return game

    def refused(self, game, line):
        with self.assertRaises(HiddenError) as caught:
            game.ask(line)
        return caught.exception.code

    def test_the_pipe_takes_named_commands_from_its_own_server_only(self):
        game = self.start()
        self.assertEqual(self.refused(game, "read 0x10000 8"), "unknown_command")
        self.assertEqual(self.refused(game, "pause perhaps"), "bad_argument")
        self.assertEqual(self.refused(game, "run 0"), "bad_argument")
        self.assertEqual(self.refused(game, "console save x"), "test_mode_required")
        self.assertEqual(game.ask("place 0x10000"), "-")             # no control, so it is never asked
        game.pipe.close()
        wrong = Pipe(game.pipe.path.rsplit("\\", 1)[1], "0" * 64, game.process)
        with self.assertRaises((HiddenError, OSError)):
            wrong.connect(5)
        # Another process of the same user, with the right token.
        code = ("import sys\nwith open(sys.argv[1], 'r+b', buffering=0) as p:\n"
                " p.write(('1 hello ' + sys.argv[2] + '\\n').encode())\n print(p.read(200))")
        other = subprocess.run([sys.executable, "-c", code, game.pipe.path, game.pipe.token], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, creationflags=0x08000000, timeout=30)
        self.assertNotIn(b"ok", other.stdout)
        self.assertEqual(game.info()["state"], "campaign")          # the real server is still served

    def test_a_network_session_gets_no_command(self):
        game = self.start("-network")
        self.assertEqual(game.info()["state"], "refused")
        for line in ("pause off", "run 24", "point 5 5", "button left down", "key a down", "hold 100"):
            self.assertEqual(self.refused(game, line), "single_player_required", line)


class Ends(WithStandin):
    def test_a_killed_server_leaves_no_game_and_the_next_start_removes_its_folder(self):
        code = (
            "import sys, time, functools; sys.path[:0] = sys.argv[1:3]\n"
            "import test_hidden_play as t\nfrom hoi4_live import config\nfrom hoi4_live.hidden import game\n"
            "g = game.HiddenGame(config.load(), True, module=t.MODULE, layout=t.standin_layout(), program=t.PROGRAM)\n"
            "g.start([], [])\ng.ready(60)\nprint(g.identity.pid, flush=True)\ntime.sleep(600)\n")
        settings = self.where / "config.json"
        settings.write_text(json.dumps({k: self.cfg.data[k] for k in ("game_dir", "user_dir", "artifacts_dir", "lock",
                                                                     "hidden")}), encoding="utf-8")
        server = subprocess.Popen([sys.executable, "-c", code, str(ROOT), str(ROOT / "tests")], stdout=subprocess.PIPE,
                                  env=dict(os.environ, HOI4_LIVE_CONFIG=str(settings)), creationflags=0x08000000)
        try:
            pid = int(server.stdout.readline())
            self.assertTrue(platform.current().pid_alive(pid))
        finally:
            server.kill()
            server.wait()
            server.stdout.close()
        end = time.monotonic() + 15
        while platform.current().pid_alive(pid) and time.monotonic() < end:
            time.sleep(0.2)
        self.assertFalse(platform.current().pid_alive(pid))
        left = [p for p in (self.where / "hidden").glob("run-*")]
        self.assertEqual(len(left), 1)
        before = listing(self.game_dir)
        game_module.clean_up(self.cfg)
        self.assertFalse(left[0].exists())
        self.assertEqual(listing(self.game_dir), before)            # the links went, what they point to stayed

    def test_an_unused_game_ends_by_itself(self):
        self.cfg.data["hidden"]["idle_minutes"] = 0.03
        self.call("hoi4_launch", mods=[])
        game = self.game
        end = time.monotonic() + 30
        while game.alive() and time.monotonic() < end:
            time.sleep(0.2)
        self.assertFalse(game.alive())
        self.assertIn("without a tool call", self.call("hoi4_status", look=False)["last_hidden_game"])

    def test_a_start_that_fails_says_why_and_opens_nothing_visible(self):
        from hoi4_live.game import process
        os.remove(self.game_dir / PROGRAM)
        (self.game_dir / PROGRAM).write_bytes(b"MZ not a program")
        with mock.patch.object(process, "launch", side_effect=AssertionError("a visible start")):
            said = self.call("hoi4_launch", refused=True, mods=[])
        self.assertTrue(said["nothing_visible_was_started"])
        self.assertIn("Ask them first", said["_text"])
        self.assertEqual(list((self.where / "hidden").glob("run-*")), [])


class EveryTool(WithStandin):
    def test_no_tool_reaches_the_real_mouse_keyboard_clipboard_or_screen(self):
        from hoi4_live.platform import windows_capture, windows_clipboard, windows_input, windows_window
        from hoi4_live.tools import registry
        self.call("hoi4_launch", mods=[], country="BLU")
        touched = []

        def never(name):
            def refuse(*args, **kwargs):
                touched.append(name)
                raise AssertionError(name + " was used for a hidden game")
            return refuse
        skip = {"hoi4_launch", "hoi4_shutdown", "hoi4_load", "hoi4_new_game"}       # the whole way has these
        with contextlib.ExitStack() as stack:
            for owner, names in ((windows_input, ("_send", "move_screen")),
                                 (windows_clipboard, ("_open",)),
                                 (windows_capture.Capturer, ("_grab",)),
                                 (windows_window.GameWindow, ("ensure_foreground", "make_visible"))):
                for name in names:
                    stack.enter_context(mock.patch.object(owner, name, never(f"{owner.__name__}.{name}")))
            stack.enter_context(mock.patch.object(self.session, "sleep", lambda seconds: time.sleep(min(seconds, .01))))
            for tool in registry.all_tools():
                if tool.name in skip:
                    continue
                for example in (tool.examples or [{"args": {}}])[:2]:
                    dispatch.call(self.session, tool.name, dict(example["args"]), cancel=Limit(15))
                    self.assertEqual(touched, [], tool.name)
                    self.assertTrue(self.game and self.game.alive(), f"{tool.name} ended the game")


class Limit:
    """A cancel flag that sets itself after some seconds."""

    def __init__(self, seconds):
        self.end = time.monotonic() + seconds

    def is_set(self):
        return time.monotonic() > self.end


if __name__ == "__main__":
    unittest.main()
