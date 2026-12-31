"""`hoi4-live modlog`: the installed command, its errors, and the example of docs/MODLOG.md run as written."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import install  # noqa: E402


def blocks(language):
    with open(os.path.join(ROOT, "docs", "MODLOG.md"), encoding="utf-8") as f:
        return re.findall(r"```%s\n(.*?)```" % language, f.read(), re.S)


class ModlogCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="hoi4live_modlog_")
        cls.prefix = os.path.join(cls.tmp, "install")
        shutil.copytree(os.path.join(ROOT, "hoi4_live"), os.path.join(cls.prefix, "app", "hoi4_live"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        cls.work = os.path.join(cls.tmp, "work")
        os.makedirs(cls.work)
        for name, text in (("game.log", blocks("text")[0]), ("pwr.json", blocks("json")[0]), ("empty.log", ""),
                           ("broken.json", '{"name": "x",'), ("wrong.json", '{"name": "x", "rules": []}')):
            with open(os.path.join(cls.work, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_command(self, *args):
        """As the installed `hoi4-live` command starts it: install.py with --prefix, from the user's folder."""
        done = subprocess.run([sys.executable, os.path.join(ROOT, "install.py"), "--prefix", self.prefix, "modlog",
                               *args], cwd=self.work, env=dict(os.environ, HOI4_LIVE_COMMAND="1"),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", timeout=120)
        return done.returncode, done.stdout, done.stderr

    def test_the_documented_example_gives_the_documented_csv(self):
        code, out, err = self.run_command("--log", "game.log", "--map", "pwr.json", "--out", "report")
        self.assertEqual(code, 0, out + err)
        self.assertIn('"german_reform": "met"', out)
        self.assertIn('"points": 12', out)
        with open(os.path.join(self.work, "report", "entity_country_GER.csv"), encoding="utf-8") as f:
            self.assertEqual(f.read().split(), blocks("text")[2].split())

    def test_help_names_the_command(self):
        code, out, err = self.run_command("--help")
        self.assertEqual(code, 0, err)
        self.assertIn("usage: hoi4-live modlog", out)
        self.assertIn("--map MAP", out)

    def test_errors_say_what_is_wrong_and_leave_no_folder(self):
        for log, mapping, said in (("none.log", "pwr.json", "no log file at"),
                                   ("empty.log", "pwr.json", "is empty"),
                                   ("game.log", "broken.json", "not valid UTF-8 JSON"),
                                   ("game.log", "wrong.json", "rules: at least one"),
                                   ("game.log", "nomap", "no map file nomap; the shipped maps are")):
            code, out, err = self.run_command("--log", log, "--map", mapping, "--out", "failed")
            self.assertEqual(code, 1, (mapping, out, err))
            self.assertIn(said, out)
            self.assertFalse(os.path.exists(os.path.join(self.work, "failed")), said)

    def test_only_modlog_takes_the_rest_of_the_line(self):
        self.assertEqual(install.split_modlog(["--prefix", "p", "modlog", "--help"]), (["--prefix", "p"], ["--help"]))
        self.assertIsNone(install.split_modlog(["play", "ITA", "modlog"]))
        self.assertIsNone(install.split_modlog(["--prefix", "modlog"]))


if __name__ == "__main__":
    unittest.main()
