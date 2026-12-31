"""Console saves and commands, without a desktop, clipboard or game."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import needs
needs.require_cv2()

from hoi4_live.errors import ToolError
from hoi4_live.game import console, menu, panels, saves


class SaveConfig(dict):
    save_prefix = "hoi4live_"


class FakeConsole:
    """The game's input line, fed by a fake clipboard and keyboard. `stray` is what arrives after each paste."""

    def __init__(self, run_line, stray=""):
        self.run_line, self.stray = run_line, stray
        self.line = self.clip = ""

    def set_text(self, text):
        self.clip = text

    def key(self, combo, times=1, delay=None):
        for _ in range(times):
            if combo == "ctrl+v":
                self.line += self.clip + self.stray
            elif combo == "backspace":
                self.line = self.line[:-1]
            elif combo == "enter":
                self.run_line(self.line)
                self.line = ""


class ConsoleSaveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.target = self.folder / "hoi4live_example.hoi4"
        self.session = MagicMock(mode="test")
        self.session.cfg = SaveConfig(timeouts={"save_seconds": 180})
        self.session.cfg.saves_dir = folder.name
        self.session.sleep = self.sleep
        self.start = self.clock = time.time()
        self.lines = []

    def sleep(self, seconds):
        self.clock += seconds

    def write(self, name, data=b"HOI4txt\nplayer=\"ABC\"\ndate=\"1936.1.1.12\"\n"):
        path = self.folder / (name + ".hoi4")
        path.write_bytes(data)
        os.utime(path, (self.clock, self.clock))           # file times follow the fake clock
        return path

    def game(self, line):
        """Like the game: the first word after "save" is the file name."""
        self.lines.append(line)
        words = line.split()
        if words[:1] == ["save"]:
            self.write(words[1])

    def run_patched(self, call, run_line=None, stray=""):
        fake = FakeConsole(run_line or self.game, stray)
        self.session.input.key = fake.key
        clock = Mock(time=lambda: self.clock, sleep=self.sleep)
        with patch.object(saves, "time", clock), patch.object(console, "time", clock), \
                patch.object(console.clipboard, "set_text", fake.set_text), \
                patch.object(console.clipboard, "Preserved"), patch.object(panels, "to_map"), \
                patch.object(menu, "clear_windows"), patch.object(console, "open_console", return_value="frame"), \
                patch.object(console, "close_console"):
            return call()

    def save(self, **kwargs):
        return self.run_patched(lambda: saves.save(self.session, "example", overwrite=False), **kwargs)

    def test_stray_v_after_the_paste_does_not_change_the_command(self):
        self.assertEqual(self.save(stray="v")["path"], str(self.target))
        self.assertEqual([p.name for p in self.folder.iterdir()], [self.target.name])
        effect = "eval_effect ABC = { add_political_power = 1 }"
        for stray in ("v", ""):
            self.lines.clear()
            self.run_patched(lambda: console.run(self.session, [effect], read=False), stray=stray)
            self.assertEqual([line.rstrip() for line in self.lines], [effect])
        self.assertEqual(self.lines, [effect])                  # without a stray letter the line is exact

    def test_a_save_under_a_near_name_is_refused_at_once(self):
        older = self.write("hoi4live_exampl")
        for name in ("hoi4live_examplev", "hoi4live_exampe", older.stem):
            with self.subTest(name):
                if name == older.stem:
                    self.write(older.stem, b"old")              # the game overwrites a save that was there before
                    self.sleep(60)
                start = self.clock
                with self.assertRaises(ToolError) as error:
                    self.save(run_line=lambda line: self.write(name))
                self.assertLess(self.clock - start, 10)
                self.assertEqual(error.exception.details["error"], "save_name_mismatch")
                self.assertEqual(error.exception.details["observed"], name + ".hoi4")
                self.assertFalse(self.target.exists())
                self.assertTrue((self.folder / (name + ".hoi4")).exists())
                (self.folder / (name + ".hoi4")).unlink()

    def test_a_missing_save_answers_before_the_client_gives_up(self):
        with self.assertRaises(ToolError) as error:
            self.save(run_line=lambda line: self.sleep(40))     # a slow game that never writes the file
        self.assertEqual(error.exception.details["error"], "save_not_written")
        self.assertLess(self.clock - self.start, 160)

    def test_a_slow_save_beside_an_older_near_name_still_succeeds(self):
        older = self.write("hoi4live_examplev")

        def tick():
            if self.clock - self.start > 100 and not self.target.exists():
                self.write(self.target.stem)

        self.session.check_cancel.side_effect = tick
        result = self.save(run_line=lambda line: None)
        self.assertEqual((result["path"], result["player"]), (str(self.target), "ABC"))
        self.assertTrue(older.exists())


if __name__ == "__main__":
    unittest.main()
