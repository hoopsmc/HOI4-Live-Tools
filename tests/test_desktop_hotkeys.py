"""Verify each shortcut through the screen it controls."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import needs
needs.require_cv2()

from hoi4_live import hotkeys
from hoi4_live.errors import ToolError
from hoi4_live.game import mapview, panels, timectl
from hoi4_live.hotkey_files import binding
from hoi4_live.tools.lowlevel import hoi4_click, hoi4_shortcuts


def session(*controls):
    rows = [binding(screen, widget, key, dict(kind="shortcut")) for screen, widget, key in controls]
    return SimpleNamespace(
        _test_hotkeys=hotkeys.Active(dict(entries=rows), {}),
        window=SimpleNamespace(size=lambda: (1920, 1080)), park_cursor=Mock(), input=Mock(),
        calibration={}, sleep=Mock(), grab=Mock(), cfg=SimpleNamespace())


class DesktopKeyTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows scan codes")
    def test_paste_keeps_the_text_input_timing_for_console_commands_and_saves(self):
        from hoi4_live.platform import windows_input as win
        elapsed, sent = [], []
        with patch.object(win, "_send", sent.append), patch.object(win.time, "sleep", elapsed.append):
            win.Input(Mock(), key_delay=0).key("ctrl+v")
        ctrl, v = win.KEYS["ctrl"][0], win.KEYS["v"][0]
        self.assertEqual([(e.u.ki.wScan, bool(e.u.ki.dwFlags & win.KEYEVENTF_KEYUP)) for e in sent],
                         [(ctrl, False), (v, False), (v, True), (ctrl, True)])
        self.assertEqual(elapsed, [0.03, 0.03, 0.02, 0])

    @unittest.skipUnless(sys.platform == "win32", "Windows scan codes")
    def test_slow_frames_see_the_modifier_before_the_letter_and_then_the_chord(self):
        from hoi4_live.platform import windows_input as win
        elapsed, down, edges = [], set(), []

        def send(event):
            key = event.u.ki
            if key.dwFlags & win.KEYEVENTF_KEYUP:
                down.remove(key.wScan)
            else:
                down.add(key.wScan)
            edges.append((sum(elapsed), down.copy()))

        with patch.object(win, "_send", send), patch.object(win.time, "sleep", elapsed.append):
            win.Input(Mock(), key_delay=0).key("shift+c")
        shift, letter = win.KEYS["shift"][0], win.KEYS["c"][0]
        # A game drawing every 50 ms used to see both keys together,
        # then only Shift for the rest of the chord.
        frames = [next(keys for when, keys in reversed(edges) if when <= t) for t in (0.05, 0.10)]
        self.assertEqual(frames, [{shift}, {shift, letter}])
        self.assertFalse(down)
        self.assertAlmostEqual(sum(elapsed), 0.18)

    def test_selected_map_button_matches_only_the_best_overlapping_layout(self):
        import numpy as np
        frame = np.zeros((31, 34, 3), dtype=np.int16)
        frame[::2] = 18
        active = frame + 40
        sprites = (frame[None], active[None], np.ones((1, 31, 34), dtype=bool))
        image = np.zeros((34, 72, 3), dtype=np.uint8)
        image[3:, :34] = active
        self.assertEqual(mapview.mapmodes.selected(image, [(0, 0), (0, 3)], sprites), (True, (17, 18)))
        image[3:, 38:] = active
        self.assertEqual(mapview.mapmodes.selected(image, [(0, 3), (38, 3)], sprites), (None, None))

    def test_find_retries_the_controls_when_only_city_names_are_read(self):
        def lines(*names):
            return None, SimpleNamespace(lines=[SimpleNamespace(text=t) for t in names])
        with patch.object(mapview.ui, "ocr_screen", side_effect=[lines("Küstrin", "Seelow"), lines("Go Home")]):
            self.assertTrue(mapview._find_open(session())[0])

    def test_a_button_can_confirm_the_year_from_the_paused_date_widget(self):
        s = session(("survey", "show_report", "shift+j"))
        s.ocr = Mock()
        s.ocr.recognize.side_effect = lambda *a, **k: SimpleNamespace(
            lines=[SimpleNamespace(text="Report" if s.input.key.called else "Berlin")])
        args = dict(screen="survey", action="show_report", visible="1936", expect="Report", press=True)
        with patch("hoi4_live.perception.topbar.read_date", return_value={"hoi4": "1936.1.1.24"}):
            with self.assertRaises(ToolError):
                hoi4_shortcuts(s, dict(args, region=[0, 0, 100, 100]))
            s.input.key.assert_not_called()
            self.assertTrue(hoi4_shortcuts(s, args).data["verified"])
        s.input.key.assert_called_once_with("shift+j")

    def test_repeat_visits_always_use_find_even_with_an_old_bookmark(self):
        s = session(("hoi4_live_places", "state_55", "shift+j"))
        s._test_hotkeys.catalogue["entries"][0]["own"] = True
        s.mode, s.window.pid = "test", 42
        s._test_hotkeys.catalogue["fingerprint"] = "run"
        with patch.object(mapview, "_find_open", return_value=(False, None)), \
                patch.object(mapview, "_press_find", return_value=(True, None)) as find, \
                patch.object(mapview.ui.clipboard, "Preserved"), patch.object(mapview.ui.clipboard, "set_text") as paste, \
                patch.object(mapview.time, "sleep"), patch.object(mapview, "camera_on_minimap") as marker:
            for sid in (55, 64, 55):
                result = mapview.go_to_id(s, sid)
                self.assertEqual((result["by"], result["id"]), ("id", sid))
        self.assertEqual(find.call_count, 3)
        self.assertEqual([call.args[0] for call in paste.call_args_list], ["55", "64", "55"])
        self.assertNotIn("shift+j", [call.args[0] for call in s.input.key.call_args_list])
        marker.assert_not_called()

    def test_a_mod_binding_is_listed_but_the_button_requires_an_immediate_label_click(self):
        s = session(("survey", "show_report", "ctrl+e"))
        s.ocr = Mock()
        row = s._test_hotkeys.catalogue["entries"][0]
        for field in ("source", "via"):
            with self.subTest(field=field):
                row["source"] = {"kind": "shortcut"}
                row[field] = {"kind": "keybind", "mod": "mod/workshop.mod"}
                args = dict(screen="survey", action="show_report", visible="1936", expect="Report")
                self.assertEqual(hoi4_shortcuts(s, args).data["buttons"][0]["key"], "ctrl+e")
                with self.assertRaisesRegex(ToolError, "hoi4_click"):
                    hoi4_shortcuts(s, dict(args, press=True))
                self.assertFalse(hotkeys.try_action(s, "survey", "show_report", lambda: self.fail("key sent")))
        s.grab.assert_not_called()
        hit = {"text": "Inspect works", "box": [36, 185, 79, 11]}
        with patch("hoi4_live.tools.lowlevel.ui.click_text", return_value=hit) as click:
            result = hoi4_click(s, {"text": "^Inspect works$", "verify": False})
        click.assert_called_once_with(s, "^Inspect works$")
        s.grab.assert_not_called()  # only the label finder needs a frame
        self.assertEqual(result.data["clicked"], hit)
        s.input.key.assert_not_called()
        s.sleep.assert_not_called()

    def test_a_builtin_shortcut_needs_a_confirmed_screen_and_a_new_result(self):
        s = session(("survey", "show_report", "shift+j"))
        s.ocr = Mock()
        frame = lambda text: SimpleNamespace(lines=[SimpleNamespace(text=text)])
        frames = iter([frame("Another panel"), frame("Survey Report"), frame("Survey"), frame("Report")])
        s.ocr.recognize.side_effect = lambda *a, **k: next(frames, frame("Report"))
        args = dict(screen="survey", action="show_report", visible="survey", expect="report", press=True)
        self.assertIn("survey", hoi4_shortcuts(s, {}).data["screens"])
        for _ in range(2):
            with self.assertRaises(ToolError):
                hoi4_shortcuts(s, args)
        s.input.key.assert_not_called()
        self.assertTrue(hoi4_shortcuts(s, args).data["verified"])
        s.input.key.assert_called_once_with("shift+j")
        with self.assertRaises(ToolError):      # already visible: nothing is pressed
            hoi4_shortcuts(s, args)
        s.ocr.recognize.side_effect = lambda *a, **k: frame("Survey")
        with self.assertRaises(ToolError):
            hoi4_shortcuts(s, args)
        self.assertEqual(s.input.key.call_count, 2)
        self.assertEqual(hotkeys.resolve(s, "survey", "show_report"), "shift+j")

    def test_a_slow_game_is_waited_for_and_a_silent_key_stays_usable(self):
        layout = {"orientation": "upper_left", "position": (0, 0), "widgets": {"F1": "x", "F2": "y"},
                  "variants": {"F1": [(1, 2)], "F2": [(1, 40)]}}
        for answer in (1, 3, 6, None):
            with self.subTest(answer=answer):
                s = session((mapview._PANEL, "x", "q"), ("survey", "report", "shift+j"))
                clock = [0.0]

                def sleep(seconds):
                    clock[0] += seconds

                def drawn():
                    return answer is not None and s.input.key.called and clock[0] >= answer

                s.sleep = sleep
                s.ocr = Mock()
                s.ocr.recognize.side_effect = lambda *a, **k: SimpleNamespace(
                    lines=[SimpleNamespace(text="Survey Report" if drawn() else "Survey")])
                with patch.object(mapview, "layout_for", return_value=layout), \
                        patch.object(mapview.time, "sleep", sleep), \
                        patch.object(mapview.mapmodes, "templates", return_value=object()), \
                        patch.object(mapview.mapmodes, "selected", side_effect=lambda *a:
                                     (drawn() or s.input.click.called, (18, 17))), \
                        patch.object(mapview, "calibrate_modes") as tooltips:
                    mapview.set_mode(s, "F1")
                tooltips.assert_not_called()
                s.input.key.assert_called_once_with("q")
                self.assertEqual(s.input.click.called, answer is None)
                s.input.reset_mock()
                clock[0] = 0.0
                args = dict(screen="survey", action="report", visible="survey", expect="report", press=True)
                if answer is None:
                    with self.assertRaises(ToolError):
                        hoi4_shortcuts(s, args)
                else:
                    self.assertTrue(hoi4_shortcuts(s, args).data["verified"])
                    self.assertLess(clock[0], answer + 0.6)
                s.input.key.assert_called_once_with("shift+j")
                self.assertEqual(hotkeys.resolve(s, "survey", "report"), "shift+j")

    def test_research_uses_the_players_key_even_when_the_carrier_is_off_screen(self):
        s = session(("topbar", "technology_button_shortcut", "ctrl+w"))
        with patch.object(panels, "current", return_value=None), patch.object(panels, "dismiss_notices"), \
                patch.object(panels, "wait_panel", return_value="research"), patch.object(panels.time, "sleep"):
            self.assertEqual(panels.open_panel(s, "research"), "research")
        s.input.key.assert_called_once_with("ctrl+w")
        self.assertEqual(s._test_hotkeys.catalogue["entries"][0]["result"], "verified")

    def test_speed_moves_just_one_level_and_never_blindly_resets_the_bar(self):
        s = session(("topbar", "button_speedup", "shift+p"))
        with patch.object(timectl.topbar, "speed_level", side_effect=[4, 5, 5]):
            self.assertEqual(timectl.set_speed(s, 5), 5)
        s.input.key.assert_called_once_with("shift+p")
        s.sleep.assert_called_once_with(.1)
        with patch.object(timectl.topbar, "speed_level", return_value=None), self.assertRaises(ToolError):
            timectl.set_speed(s, 3)
        self.assertEqual(s.input.key.call_count, 1)

    def test_find_honours_a_removed_binding_and_confirms_the_fallback_before_pasting(self):
        s = session((mapview._PANEL, "open_find_view_button", ""))
        seen = object()
        with patch.object(mapview.mapmodes_layout, "click_button", return_value=True) as click, \
                patch.object(mapview, "_find_open", return_value=(True, seen)), patch.object(mapview.time, "sleep"):
            self.assertEqual(mapview._press_find(s), (True, seen))
        click.assert_called_once_with(s, "mapmodes_interface", mapview._PANEL, "open_find_view_button")
        s.input.key.assert_not_called()

    def test_map_slot_uses_the_mod_chord_and_verifies_the_selected_sprite(self):
        s = session((mapview._PANEL, "mapmode_button_5", "ctrl+k"))
        layout = {"orientation": "lower_right", "position": (-600, -200),
                  "widgets": {"F4": "mapmode_button_5"}, "variants": {"F4": [(570, 60)]}}
        off, on = (False, (1900, 949)), (True, (1900, 949))
        with patch.object(mapview, "layout_for", return_value=layout), patch.object(mapview.time, "sleep"), \
                patch.object(mapview.mapmodes, "templates", return_value=object()), \
                patch.object(mapview.mapmodes, "selected", side_effect=[off, on, on]) as selected:
            self.assertEqual(mapview.set_mode(s, "F4"), "F4")
            self.assertEqual(mapview.set_mode(s, "F4"), "F4")
        self.assertEqual(selected.call_args.args[1], [(1890, 940)])
        s.input.key.assert_called_once_with("ctrl+k")
        s.input.click.assert_not_called()
        self.assertEqual(s._test_hotkeys.catalogue["entries"][0]["result"], "verified")

    def test_focused_text_box_makes_a_failed_map_chord_fall_back_to_the_button(self):
        s = session((mapview._PANEL, "x", "q"))
        layout = {"orientation": "upper_left", "position": (0, 0), "widgets": {"F1": "x"},
                  "variants": {"F1": [(1, 2)]}}
        with patch.object(mapview, "layout_for", return_value=layout), \
                patch.object(mapview.mapmodes, "templates", return_value=object()), \
                patch.object(mapview.mapmodes, "selected", side_effect=lambda *a:
                             (s.input.click.called, (18, 17))):
            mapview.set_mode(s, "F1")
        s.input.key.assert_called_once_with("q")
        s.input.click.assert_called_once_with(18, 17)
        self.assertEqual(s._test_hotkeys.catalogue["entries"][0]["result"], "unconfirmed")
