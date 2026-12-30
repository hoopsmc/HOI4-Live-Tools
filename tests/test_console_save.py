"""Windows console save writes, without a desktop, clipboard or game."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import needs
needs.require_cv2()

from hoi4_live.errors import ToolError
from hoi4_live.game import saves


class SaveConfig(dict):
    save_prefix = "hoi4live_"


class ConsoleSaveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name, "hoi4live_example.hoi4")
        self.other = self.target.with_name("hoi4live_examplev.hoi4")
        self.session = Mock(mode="test")
        self.session.cfg = SaveConfig(timeouts={"save_seconds": 180})
        self.session.cfg.saves_dir = folder.name
        self.clock = time.time()

    def save(self, write):
        def sleep(seconds):
            self.clock += seconds
        with patch.object(saves, "time", time=Mock(side_effect=lambda: self.clock), sleep=sleep), \
                patch.object(saves.console, "run", side_effect=lambda *a, **kw: write()) as run, \
                patch("sys.platform", "win32"):
            try:
                return saves.save(self.session, "example", overwrite=False)
            finally:
                run.assert_called_once_with(self.session, ["save hoi4live_example"], read=False)

    def test_stray_v_is_a_prompt_error_and_never_bound_as_the_requested_save(self):
        start = self.clock
        with self.assertRaises(ToolError) as error:
            self.save(lambda: self.other.write_bytes(b"HOI4txt"))
        self.assertLess(self.clock - start, 5)
        self.assertEqual(error.exception.details["error"], "save_name_mismatch")
        self.assertIn(self.other.name, str(error.exception))
        self.assertFalse(self.target.exists())
        self.assertEqual(self.other.read_bytes(), b"HOI4txt")

    def test_preexisting_sibling_does_not_short_circuit_a_slow_exact_save(self):
        self.other.write_bytes(b"old")
        start = self.clock

        def tick():
            if self.clock - start == 6:
                self.target.write_bytes(b"HOI4txt\nplayer=\"ABC\"\ndate=\"1936.1.1.12\"\n")

        self.session.check_cancel.side_effect = tick
        result = self.save(lambda: None)
        self.assertEqual(result["path"], str(self.target))
        self.assertEqual(result["player"], "ABC")
        self.assertEqual(self.other.read_bytes(), b"old")
