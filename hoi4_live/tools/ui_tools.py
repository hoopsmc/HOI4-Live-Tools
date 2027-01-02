"""hoi4_ui_inspect: the controls of a hidden game, read from the game itself."""

import re

from .. import hidden
from ..errors import ToolError
from .common import result
from .registry import tool


@tool("hoi4_ui_inspect",
      "Hidden game on Windows: list what is on the screen without a picture. Every button and text with its name, "
      "the windows around it (path), its text and its place. window keeps one window by name, pattern filters by "
      "text or path. Press a control with hoi4_click text=<its text or name>.",
      {"properties": {
          "window": {"type": "string", "description": "only inside this window, for example topbar or ingamemenu"},
          "pattern": {"type": "string", "description": "regex on text or path"},
          "buttons_only": {"type": "boolean", "default": False},
          "limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 120}}},
      family="lowlevel", read_only=True, lock="none",
      examples=[{"args": {}}, {"args": {"window": "topbar", "buttons_only": True}}])
def hoi4_ui_inspect(session, args):
    game = hidden.of(session)
    if not game:
        raise ToolError("The controls can be listed in a hidden game only. Start one with hoi4_launch, or use "
                        "hoi4_screenshot and hoi4_ocr on a visible game.", {"error": "needs_hidden_game"})
    if args.get("pattern"):
        try:
            re.compile(args["pattern"])
        except re.error as exc:
            raise ToolError(f"pattern is no regular expression: {exc}", {"field": "pattern"})
    rows, total = game.controls.listing(args.get("window"), args.get("pattern"), 100000)
    if args["buttons_only"]:
        rows = [row for row in rows if row["button"]]
        total = len(rows)
    return result(f"{total} control(s) on the {game.screen()} screen", controls=rows[:args["limit"]], total=total)
