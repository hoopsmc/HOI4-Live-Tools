"""MCP hints: every tool of the desktop server, the play server and the native runtime has an explicit value.

A new tool without an entry here (desktop server) or in native/tool_hints.json (native runtime) fails."""

import needs  # noqa: E402
needs.require_cv2()  # the tool registry imports cv2

import json
import os
import re
import unittest

from hoi4_live import tools  # noqa: F401  (registers tools)
from hoi4_live.analytics import mcp as analytics_mcp
from hoi4_live.play import supervisor
from hoi4_live.tools import registry

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

READ, WRITE, DESTRUCTIVE = "read", "write", "destructive"
HINTS = {READ: (True, None), WRITE: (False, False), DESTRUCTIVE: (False, True)}


def names(text):
    return ["hoi4_" + n for n in text.split()]


DESKTOP = {}
for effect, group in (
        (READ, "ocr ui_inspect status save_query screen memory factories flags wait_for metrics series events_query"),
        (WRITE, "screenshot hover prepare lock logs state briefing map clock journal check_trigger check_focus "
                "sweep_loc economy_graph"),
        (DESTRUCTIVE, "click key shortcuts type scroll drag launch new_game load save shutdown console eval_effect "
                      "fire_event scenario time popups telemetry research production construction focus politics "
                      "decisions diplomacy peace army orders navy_air front advance standing governor "
                      "smoke_namespace test")):
    DESKTOP.update(dict.fromkeys(names(group), effect))


def hint(listing):
    ann = listing["annotations"]
    return ann.get("readOnlyHint"), ann.get("destructiveHint")


def native_table():
    with open(os.path.join(ROOT, "native", "tool_hints.json"), encoding="utf-8") as f:
        return json.load(f)


class DesktopHintTests(unittest.TestCase):
    def test_every_tool_has_the_listed_value(self):
        listed = {t.name: hint(t.listing()) for t in registry.all_tools() if t.name.startswith("hoi4_")}
        self.assertEqual(listed, {name: HINTS[effect] for name, effect in DESKTOP.items()})

    def test_a_tool_is_not_read_only_unless_it_says_so(self):
        @registry.tool("test_unflagged", "test only", lock="none")
        def _unflagged(session, args):
            return "ok"

        try:
            self.assertEqual(hint(registry.get("test_unflagged").listing()), (False, False))
        finally:
            registry._TOOLS.pop("test_unflagged", None)

    def test_play_server_extras(self):
        listed = {t["name"]: hint(t) for t in supervisor.EXTRA_TOOLS}
        reads = names("metrics series events_query")
        expected = dict.fromkeys(reads, (True, None))
        expected.update(dict.fromkeys(names("batch run"), (False, True)))
        self.assertEqual(listed, expected)
        self.assertEqual({t["name"]: hint(t) for t in analytics_mcp.TOOLS}, dict.fromkeys(reads, (True, None)))


class NativeHintTests(unittest.TestCase):
    """The table of the native runtime, checked without building it. The Rust tests check the served lists."""

    def setUp(self):
        self.table = native_table()
        self.listed = [name for effect in (READ, WRITE, DESTRUCTIVE) for name in self.table[effect]]
        with open(os.path.join(ROOT, "skills", "hoi4-campaign-playbook", "tools.schema.json"),
                  encoding="utf-8") as f:
            self.catalogue = json.load(f)["tools"]

    def test_one_entry_per_tool(self):
        self.assertEqual(sorted(self.listed), sorted(set(self.listed)))
        self.assertEqual(sorted(set(self.catalogue) - set(self.listed)), [])
        linux = set()
        folder = os.path.join(ROOT, "native", "src", "launch", "linux")
        for base, _dirs, files in os.walk(folder):
            for name in files:
                if name.endswith(".rs"):
                    with open(os.path.join(base, name), encoding="utf-8") as f:
                        linux.update(re.findall(r'"name"\s*:\s*"(hoi4_[a-z0-9_]+)"', f.read()))
        self.assertTrue(linux)
        self.assertEqual(sorted(linux - set(self.listed)), [])

    def test_no_read_takes_the_input_lease(self):
        leased = {n for n, t in self.catalogue.items() if "lease_token" in json.dumps(t["inputSchema"])}
        self.assertEqual(sorted(leased & set(self.table[READ])), [])

    def test_known_values(self):
        for name in names("save_edit time ui_inspect logs screenshot fact_save"):
            self.assertIn(name, self.table[WRITE])
        for name in names("console save orders ui_act plan plan_run autopilot skill_save skill_run"):
            self.assertIn(name, self.table[DESTRUCTIVE])
        for name in names("overview session snapshot wait_change"):
            self.assertIn(name, self.table[READ])


if __name__ == "__main__":
    unittest.main()
