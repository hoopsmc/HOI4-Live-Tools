"""scripts/hidden_check.py from start to end over MCP, with the stand-in program instead of the game."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import helpers

sys.path.insert(0, str(Path(helpers.ROOT) / "scripts"))
from test_hidden_play import BUILD, MODULE, PROGRAM, listing, made_up_game


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WhoseWindow(unittest.TestCase):
    def test_a_reused_process_number_does_not_make_a_program_ours(self):
        """Process numbers are used again: an older program, or the next owner of a number, is not of this check."""
        import hidden_check

        class Made(hidden_check.Desktop):
            def __init__(self):
                self.born, self.tree, self.ours = {50: 1000, 60: 900, 51: 1100, 52: 1200}, {60: 50, 51: 50, 52: 51}, {50: 1000}

            def _born(self, pid):
                return self.born.get(pid)

            def _parents(self):
                return self.tree
        desktop = Made()
        desktop._family()
        self.assertEqual(sorted(desktop.ours), [50, 51, 52])        # 60 is older than the server
        desktop.born.update({51: 1500, 70: 1600})                   # 51 ended, and another program has its number
        desktop.tree.update({51: 4, 70: 51})
        desktop._family()
        self.assertEqual([pid for pid in (50, 51, 52, 60, 70) if desktop._is_ours(pid)], [50, 52])


@unittest.skipUnless(sys.platform == "win32" and (BUILD / PROGRAM).is_file() and MODULE.is_file(), "no stand-in built")
class HiddenCheck(unittest.TestCase):
    def test_both_runs_pass_and_leave_nothing(self):
        with tempfile.TemporaryDirectory(prefix="hidden check ") as temp:
            where = Path(temp)
            game = made_up_game(where)
            os.remove(game / "winmm.dll")
            before = listing(game)
            (where / "user" / "save games").mkdir(parents=True)
            (where / "app").mkdir()
            config = {"game_dir": str(game), "user_dir": str(where / "user"), "artifacts_dir": str(where / "artifacts"),
                      "lock": {"path": str(where / "desktop.lock")},
                      "hidden": {"folder": str(where / "hidden"), "size": [1280, 720], "memory_to_start_gb": 0.5,
                                 "memory_floor_gb": 0.2, "answer_seconds": 1}}
            (where / "config.json").write_text(json.dumps(config), encoding="utf-8")
            server = Path(helpers.ROOT) / "tests" / "standin_server.py"
            (where / "app" / "hoi4-live-tools.cmd").write_text(f'@"{sys.executable}" "{server}"\n', encoding="utf-8")
            (where / "hoi4-live.cmd").write_text('@echo {"hidden_games": []}\n', encoding="utf-8")
            env = dict(os.environ, HOI4_LIVE_CONFIG=str(where / "config.json"), PYTHONPATH=helpers.ROOT)
            done = subprocess.run([sys.executable, str(Path(helpers.ROOT) / "scripts" / "hidden_check.py"), "--prefix",
                                   str(where), "--event", "test.1", "--tag", "RED",
                                   "--result", str(where / "check.json")], env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=900, creationflags=0x08000000)
            said = done.stderr.decode("utf-8", "replace")[-3000:]
            report = json.loads(done.stdout.decode("utf-8", "replace") or "{}")
            self.assertTrue(report.get("passed"), f"{report.get('failed')}\n{said}")
            self.assertEqual(done.returncode, 0)
            self.assertGreater(report["steps"][0]["result"]["answers"], 1)     # a slow start answers more than once
            self.assertEqual(listing(game), before)
            self.assertEqual([p.name for p in (where / "hidden").iterdir()], ["saves"])


if __name__ == "__main__":
    unittest.main()
