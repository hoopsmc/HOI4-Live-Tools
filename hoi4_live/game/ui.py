"""Generic UI helpers built on capture + OCR + input: find text on screen, click it, wait for a condition.

These are the resolution-independent primitives the menu, console and later campaign actions are built from:
nothing here uses fixed pixel positions.
"""

import re
import time

from .. import hidden
from ..desktop import clipboard
from ..errors import ToolError
from ..perception import screen as screen_mod


def ocr_screen(session, img=None, region=None, scale=None):
    img = session.grab() if img is None else img
    return img, session.ocr.recognize(img, region=region, scale=scale)


def find_text(session, pattern, img=None, region=None, scale=None, exact=False):
    img, res = ocr_screen(session, img, region, scale)
    if exact:
        rx = re.compile(r"^\W*" + pattern + r"\W*$", re.I)
        lines = screen_mod.matching(rx, res.lines)
    else:
        lines = screen_mod.find_text(res, pattern)
    return img, lines, res


def click_text(session, pattern, region=None, exact=False, index=0, settle=0.6, retries=2, scale=None,
               prefer="top", park=True):
    """Click the centre of the OCR line matching pattern. Returns the clicked line's text and box. The cursor
    is parked afterwards so its tooltip does not cover the next screen."""
    game = hidden.of(session)
    if game:
        hit = _press_label(game, pattern, region, exact, index, prefer)
        if hit:
            time.sleep(settle)
            return hit
    session.park_cursor()
    last = None
    for attempt in range(retries + 1):
        # small button labels can be missed at 1x on a full screen: later attempts read at 2x
        s = scale if attempt == 0 else 2.0
        img, lines, res = find_text(session, pattern, region=region, exact=exact, scale=s)
        if lines:
            if prefer == "bottom":
                lines = sorted(lines, key=lambda l: -l.box[1])
            line = lines[min(index, len(lines) - 1)]
            x, y = line.center
            session.input.click(x, y)
            if park:
                session.park_cursor()
            time.sleep(settle)
            return {"text": line.text, "box": line.box}
        last = [l.text for l in res.lines][:25]
        time.sleep(0.8)
    raise ToolError(f"text matching '{pattern}' not found on screen", {"seen": last})


def _press_label(game, pattern, region, exact, index, prefer):
    """A control of a hidden game by its text, or by its name. None when nothing fits, then the picture decides."""
    nodes = game.controls.find(r"^\W*(?:" + pattern + r")\W*$" if exact else pattern, pattern=True)
    if not nodes and re.fullmatch(r"\w+", pattern):
        nodes = game.controls.find(pattern)
    where = game.controls.places(nodes[:200]) if nodes else {}
    width, height = game.size
    x0, y0, w, h = region or (0, 0, width, height)
    rows = sorted((where[n.address][1], where[n.address][0], i, n) for i, n in enumerate(nodes[:200])
                  if n.address in where and x0 <= where[n.address][0] < x0 + w and y0 <= where[n.address][1] < y0 + h)
    if prefer == "bottom":
        rows.reverse()
    for row in rows[min(index, len(rows) - 1):] if rows else []:
        try:
            done = game.controls.press_node(row[3])
        except ToolError as exc:
            if exc.details.get("error") not in ("control_covered", "control_gone"):
                raise
            continue
        return {"text": done["text"] or done["name"], "box": [done["x"], done["y"], 1, 1], "control": done["path"]}
    return None


def enter_text(session, text, clear=50):
    """Replace the text of the focused field. The real desktop pastes, a hidden game types."""
    session.input.key("end")
    session.input.key("backspace", times=clear, delay=0.01)
    if hidden.of(session):
        session.input.type_text(text)
        return
    with clipboard.Preserved():
        clipboard.set_text(text)
        time.sleep(0.05)
        session.input.key("ctrl+v")


def wait_for(session, predicate, timeout=30.0, interval=0.8, what="condition"):
    """Poll predicate(img) on fresh screenshots until it returns a truthy value."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        session.check_cancel()
        img = session.grab()
        v = predicate(img)
        if v:
            return v, img
        time.sleep(interval)
    raise ToolError(f"timed out after {int(timeout)} s waiting for {what}")


def classify(session, img=None):
    img = session.grab() if img is None else img
    idle = session.logs.idle_seconds("game")
    return screen_mod.classify(img, session.ocr, idle), img
