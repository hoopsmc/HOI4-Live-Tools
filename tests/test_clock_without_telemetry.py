"""hoi4_clock without the telemetry mod: pause and resume work, and the date names its source or stays unknown."""

import needs  # noqa: E402
needs.require_cv2()

import contextlib
import threading
import unittest
from unittest import mock

from hoi4_live.errors import ToolError
from hoi4_live.tools import campaign_loop_tools as loop


class NoRecords:
    def player(self):
        return None

    def day(self, tag=None):
        return None


class OneRecord(NoRecords):
    def day(self, tag=None):
        return {"_date": "1936.3.4.12", "n": 63, "_wall": 0}


def missing():
    raise ToolError("campaign telemetry is not installed", {"error": "campaign_telemetry_required"})


class Fake:
    """Only what hoi4_clock needs; None for a source means that source cannot answer."""

    def __init__(self, telemetry=None, memory=None, screen=None, foreground=True, method="printwindow"):
        self.store, self.memory, self.screen = telemetry, memory, screen
        self.mode = "campaign"
        self.clock = None
        self.ocr = None
        self.ui_mutex = threading.RLock()
        self.lock = mock.Mock(hold=lambda purpose: contextlib.nullcontext())
        self.window = mock.Mock(is_foreground=lambda: foreground)
        self.capturer = mock.Mock(last_method=method)

    @property
    def telemetry(self):
        return self.store if self.store is not None else missing()

    def memory_snapshot(self, clock_only=False):
        if self.memory is None:
            raise ToolError("no reader", {"error": "reader_unavailable"})
        return {"date": self.memory}

    def grab(self, focus=None):
        if self.screen is None:
            raise ToolError("the game is not running")
        return self.screen


def read_screen(img, ocr):
    return {"hoi4": img} if img != "menu" else {"error": "no date"}


@mock.patch.object(loop.topbar, "read_date", read_screen)
class ClockWithoutTelemetryTests(unittest.TestCase):
    def status(self, session):
        res = loop.hoi4_clock(session, {"action": "status"})
        return res.data["date"], res.data["date_source"], res.summary

    def test_telemetry_record_comes_first(self):
        got = self.status(Fake(telemetry=OneRecord(), memory="1936.5.5.5", screen="1936.6.6.6"))
        self.assertEqual(got[:2], ("1936.3.4.12", "telemetry"))

    def test_telemetry_missing_uses_memory(self):
        for store in (None, NoRecords()):
            got = self.status(Fake(telemetry=store, memory="1936.5.5.5", screen="1936.6.6.6"))
            self.assertEqual(got, ("1936.5.5.5", "memory", "clock: 1936.5.5.5 (from memory)"))

    def test_memory_missing_uses_the_screen(self):
        got = self.status(Fake(screen="1936.6.6.6"))
        self.assertEqual(got[:2], ("1936.6.6.6", "screen"))

    def test_no_source_means_unknown(self):
        for screen in (None, "menu"):
            self.assertEqual(self.status(Fake(screen=screen)), (None, None, "clock: date unknown"))

    def test_another_window_is_not_read_as_the_game(self):
        got = self.status(Fake(screen="1936.6.6.6", foreground=False, method="ddagrab"))
        self.assertEqual(got[:2], (None, None))

    def test_a_record_from_a_left_game_is_not_reported(self):
        session = Fake(telemetry=OneRecord())
        session.date_uncertain = True
        self.assertEqual(self.status(session)[:2], (None, None))

    def test_pause_and_resume_need_no_telemetry(self):
        for action, running in (("pause", False), ("resume", True)):
            with mock.patch.object(loop.clock_mod, "set_running", return_value=True) as toggle:
                session = Fake(memory="1936.5.5.5")
                res = loop.hoi4_clock(session, {"action": action})
            toggle.assert_called_once_with(session, running)
            self.assertTrue(res.data["changed"])
            self.assertEqual(res.data["date_source"], "memory")
            self.assertIn("running" if running else "paused", res.summary)


if __name__ == "__main__":
    unittest.main()
