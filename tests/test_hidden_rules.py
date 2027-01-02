"""Hidden play: what must refuse before anything starts, and how the game is found. Needs no game and no stand-in."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers

from hoi4_live import platform
from hoi4_live.errors import ToolError
from hoi4_live.hidden import backend, layout
from hoi4_live.tools import dispatch, registry


class Layouts(unittest.TestCase):
    def test_every_table_is_complete_and_names_its_build(self):
        files = sorted(layout.FOLDER.glob("windows-*.json"))
        self.assertTrue(files)
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertRegex(path.stem, "^windows-[0-9A-F]+$")
            self.assertEqual(layout.Layout(data).sha256, data["sha256"])
            del data["addresses"]["idler"]
            with self.assertRaisesRegex(ValueError, "idler"):
                layout.Layout(data)

    def test_an_unknown_build_is_refused_with_both_versions(self):
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "hoi4.exe"
            exe.write_bytes(b"another build")
            with self.assertRaises(ToolError) as caught:
                layout.for_executable(exe, "9.9.9")
        text = str(caught.exception)
        self.assertIn("9.9.9", text)
        self.assertIn(layout.tables()[0].game_version, text)
        self.assertIn("Ask them first", text)


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class OnWindows(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="hidden rules ü ")
        self.addCleanup(temp.cleanup)
        self.where = Path(temp.name)
        self.session = helpers.make_session(str(self.where))
        self.addCleanup(platform.set_backend, None)
        self.addCleanup(self.session.shutdown)
        self.session.cfg.data.setdefault("hidden", {})["folder"] = str(self.where / "hidden")

    def launch(self, **args):
        out = dispatch.call(self.session, "hoi4_launch", args)
        return bool(out.get("isError")), out["structuredContent"], out["content"][0]["text"]

    def game(self):
        folder = self.where / "Spiele" / "Hearts of Iron IV"
        folder.mkdir(parents=True)
        (folder / "hoi4.exe").write_bytes(b"another build")
        self.session.cfg.game_dir = str(folder)
        return folder

    def test_an_unknown_build_starts_neither_a_hidden_nor_a_visible_game(self):
        from hoi4_live.game import process
        self.game()
        with mock.patch.object(process, "launch", side_effect=AssertionError("visible start")), \
                mock.patch.object(backend.HiddenGame, "_launch", side_effect=AssertionError("hidden start")):
            failed, data, text = self.launch(mods=[])
        self.assertTrue(failed)
        self.assertEqual(data["error"], "unsupported_build")
        self.assertTrue(data["ask_person_first"])
        self.assertIn("visible=true", text)
        self.assertEqual(list(self.where.glob("hidden/run-*")), [])

    def test_a_game_of_the_person_is_never_taken_over(self):
        """Without visible or attach no window of a game is used, whatever runs on the desktop."""
        from hoi4_live.desktop import win32
        with mock.patch.object(win32, "find_processes", return_value=[4242], create=True):
            self.assertFalse(self.session.window.find())
            out = dispatch.call(self.session, "hoi4_click", {"x": 5, "y": 5})
        self.assertTrue(out["isError"])
        self.assertIn("attach=true", out["content"][0]["text"])

    def test_the_game_is_found_in_a_second_steam_library(self):
        import winreg
        steam, second = self.where / "Steam", self.where / "Zweite Platte" / "SteamLibrary"
        game = second / "steamapps" / "common" / "Hearts of Iron IV"
        game.mkdir(parents=True)
        (game / "hoi4.exe").write_bytes(b"")
        (steam / "steamapps").mkdir(parents=True)
        listed = "".join(f'"{n}"\n{{\n"path"\t\t"{str(p)}"\n}}\n'.replace("\\", "\\\\") for n, p in enumerate((steam, second)))
        (steam / "steamapps" / "libraryfolders.vdf").write_text('"libraryfolders"\n{\n' + listed + "}\n", encoding="utf-8")
        with mock.patch.object(winreg, "QueryValueEx", return_value=(str(steam), 1)), \
                mock.patch.object(winreg, "OpenKey", mock.MagicMock()):
            self.assertEqual(platform.detect().game_dir() if hasattr(platform, "detect")
                             else platform.current().game_dir(), str(game))

    def test_the_description_tells_the_agent_to_ask_before_a_visible_game(self):
        text = " ".join(registry.get("hoi4_launch").description.split()).lower()
        self.assertIn("ask", text)
        self.assertIn("visible=true", text)


if __name__ == "__main__":
    unittest.main()
