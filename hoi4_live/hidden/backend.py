"""A hidden game behind the same four objects every tool uses: window, capture, input, clipboard.

`open_game` starts one and puts it into the session, `settle` takes it out again. While it is in, the clipboard, the
mouse, the keyboard and the windows of this computer cannot be reached through the platform layer at all.
"""

import contextlib
import copy
import logging
import os
import threading
import time
import weakref

from .. import platform as platforms
from ..errors import GameNotRunning, ToolError
from ..platform import key_hazards
from . import of, picture
from .game import HiddenGame, settings
from .host import HiddenError
from .layout import VISIBLE_HINT

log = logging.getLogger("hoi4_live.hidden")

SESSION_FIELDS = ("window", "capturer", "input", "cfg", "logs", "platform", "lock", "image_mode")
NOT_HIDDEN = {
    "test_hotkeys": "Temporary shortcuts need a visible game. A hidden game presses buttons by name instead: list "
                    "them with hoi4_ui_inspect, press one with hoi4_click and text.",
    "prepare_dlc": None,
    "allow_user_dir_mismatch": None,
}


def default_here(session):
    """Hidden is the normal start on Windows. Elsewhere nothing changes."""
    return getattr(getattr(session, "platform", None), "name", None) == "windows"


class Frame:
    """What `session.grab()` returns for a hidden game. The picture is taken when somebody looks at its points, and
    at the latest before the next input. Readers that know `game` need no picture at all."""

    def __init__(self, game):
        self.game, self._pixels, self._failed = game, None, None
        self._lock = threading.Lock()

    @property
    def shape(self):
        return (self.game.size[1], self.game.size[0], 3)

    def develop(self, quiet=False):
        with self._lock:
            if self._pixels is None and self._failed is None:
                try:
                    self._pixels = picture.take(self.game)
                except ToolError as exc:
                    self._failed = exc
        if self._failed is not None and not quiet:
            raise self._failed
        return self._pixels

    def __array__(self, dtype=None, copy=None):
        pixels = self.develop()
        return pixels if dtype is None else pixels.astype(dtype)

    def __getitem__(self, part):
        return self.develop()[part]

    def __len__(self):
        return self.shape[0]

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.develop(), name)


class HiddenWindow:
    """Same questions as the real window. It has no place on a screen and never the focus."""

    def __init__(self, game):
        self.game, self.frame = game, None

    @property
    def pid(self):
        return self.game.identity.pid if self.game.identity else None

    @property
    def identity(self):
        return self.game.identity

    def find(self):
        return self.pid if self.game.alive() else None

    def require(self):
        if not self.game.alive():
            raise GameNotRunning((self.game.reason or "The hidden game has ended") + ". Use hoi4_launch to start one.")
        return self.pid

    def process_ids(self):
        return [self.pid]

    def bind_identity(self, identity):
        return None

    def client(self):
        self.require()
        return (0, 0) + tuple(self.game.size)

    def size(self):
        return tuple(self.game.size)

    def frame_scale(self):
        return 1.0, 1.0

    def title(self):
        return "Hearts of Iron IV (hidden)"

    def is_foreground(self):
        return False

    def ensure_foreground(self):
        self.require()

    def pin_client(self):
        return False

    def close_notepad_logs(self, only=None):
        return []


class HiddenCapturer:
    last_method = "hidden"

    def __init__(self, game):
        self.game, self._open = game, []

    def grab(self, method=None):
        self.game.need()
        frame = Frame(self.game)
        self._open = [r for r in self._open if r() is not None] + [weakref.ref(frame)]
        return frame

    def develop(self):
        """Before an input: pictures somebody still holds must show the moment before it."""
        waiting, self._open = self._open, []
        for frame in waiting:
            frame = frame()
            if frame is not None:
                frame.develop(quiet=True)


class HiddenInput:
    """Pointer and keys inside the hidden game. Nothing reaches the mouse or the keyboard of this computer."""

    def __init__(self, game, capturer):
        self.game, self.capturer = game, capturer

    def _at(self, x, y, clamp=False):
        width, height = self.game.size
        if clamp:
            return min(max(0, int(x)), width - 1), min(max(0, int(y)), height - 1)
        if not (0 <= x < width and 0 <= y < height):
            raise ToolError(f"point ({x}, {y}) is outside the game picture {width}x{height}",
                            {"client_size": [width, height]})
        return int(x), int(y)

    def move(self, x, y, glide=0.0):
        x, y = self._at(x, y)
        self.capturer.develop()
        self.game.point(x, y)
        self.game.frames(2)
        return x, y

    def click(self, x, y, button="left", clicks=1, hold=None, settle=None):
        if button not in ("left", "right", "middle"):
            raise ToolError(f"unknown mouse button '{button}' (left, right, middle)")
        x, y = self._at(x, y)
        self.capturer.develop()
        for _ in range(clicks):
            self.game.click(x, y, button)

    def mouse_down(self, button="left"):
        self.game.ask(f"button {button} down")
        self.game.frames(2)

    def mouse_up(self, button="left"):
        self.game.ask(f"button {button} up")
        self.game.frames(2)

    def drag(self, x0, y0, x1, y1, button="left", seconds=0.6):
        self.move(x0, y0)
        self.mouse_down(button)
        try:
            steps = max(10, int(seconds * 30))
            for step in range(1, steps + 1):
                part = step / steps
                self.game.point(*self._at(x0 + (x1 - x0) * part, y0 + (y1 - y0) * part, clamp=True))
                self.game.frames(1)
        finally:
            self.mouse_up(button)

    def scroll(self, x, y, notches):
        x, y = self._at(x, y)
        self.capturer.develop()
        self.game.wheel(x, y, int(notches))

    def park(self, fx, fy):
        return None

    def key(self, combo, times=1, delay=None):
        parts = [p.strip().lower() for p in combo.split("+") if p.strip()] if combo != "+" else ["add"]
        if not parts:
            raise ToolError("empty key combination")
        if parts == ["ctrl", "v"]:
            raise ToolError("A hidden game never uses the clipboard. Type the text with hoi4_type.",
                            {"error": "hidden_no_clipboard"})
        why = key_hazards.reserved(parts[:-1], parts[-1])
        if why:
            raise ToolError(why, {"error": "input_reserved_chord"})
        self.capturer.develop()
        for _ in range(max(1, int(times))):
            held = []
            try:
                for name in parts:
                    self.game.ask(f"key {name} down")
                    held.append(name)
                    self.game.frames(2)
            finally:
                for name in reversed(held):
                    self.game.ask(f"key {name} up")
            self.game.frames(2)

    def key_down(self, name):
        self.capturer.develop()
        self.game.ask(f"key {name} down")
        self.game.frames(2)

    def key_up(self, name):
        self.game.ask(f"key {name} up")
        self.game.frames(2)

    def type_text(self, text):
        self.capturer.develop()
        lines = text.split("\n")
        for number, line in enumerate(lines):
            if line:
                self.game.write(line)
            if number + 1 < len(lines):
                self.key("enter")


class _NoClipboard:
    def __getattr__(self, name):
        raise ToolError("A hidden game never uses the clipboard of this computer.", {"error": "hidden_no_clipboard"})


class HiddenPlatform:
    """The real platform without its ways to the person's desktop."""

    def __init__(self, real):
        self.real = real

    def __getattr__(self, name):
        return getattr(self.real, name)

    def clipboard(self):
        return _NoClipboard()

    def _never(self, *args, **kwargs):
        raise ToolError("A hidden game is open. The desktop of this computer stays untouched.",
                        {"error": "hidden_game_open"})

    make_window = make_capturer = make_input = launch_game = recording_input_args = _never


# ---------------------------------------------------------------------- the session
def _enter(session, game):
    """Point the session at the hidden game and keep what was there."""
    from ..desktop.lock import DesktopLock
    from ..game.logs import Logs
    session._before_hidden = {name: getattr(session, name) for name in SESSION_FIELDS}
    cfg = copy.copy(session.cfg)
    cfg.data = copy.deepcopy(session.cfg.data)
    cfg.user_dir = str(game.folder.profile)
    session.cfg, session.hidden = cfg, game
    session.window, session.capturer = HiddenWindow(game), HiddenCapturer(game)
    session.input = HiddenInput(game, session.capturer)
    session.logs = Logs(cfg.logs_dir)
    session.image_mode = "errors" if session.image_mode == "all" else session.image_mode
    session.platform = HiddenPlatform(session.platform)
    platforms.set_backend(session.platform)
    # Nobody else can steer this game, so the lock of the shared desktop stays free for others.
    lock = os.path.join(cfg.artifacts_dir, "hidden", "steering.lock")
    os.makedirs(os.path.dirname(lock), exist_ok=True)
    session.lock = DesktopLock(lock, 600, 20, backend=session.platform)
    session.launched_pid, session.launched_identity = game.identity.pid, game.identity
    session._telemetry = None


def settle(session):
    """Take an ended hidden game out of the session. Cheap when there is none."""
    game = of(session)
    if game is None or game.alive():
        return None
    game._end()
    before = session._before_hidden
    with_lock, session.lock = session.lock, before["lock"]
    with_lock.release_all()
    platforms.set_backend(before["platform"])
    for name, value in before.items():
        setattr(session, name, value)
    session.hidden = None
    session.hidden_ended = game.reason
    if game.opening and not game.opening.told:
        session.hidden_failed = game.opening.failure
    session.launched_pid = session.launched_identity = None
    session._telemetry = None
    if getattr(session, "native_reader", None):
        session.native_reader.close()
    return game


def close(session, force=False):
    """End the hidden game of this session and put the session back."""
    game = of(session)
    report = game.close(force)
    settle(session)
    return report


def touch(session):
    game = of(session)
    if game:
        game.last_used = time.monotonic()


def _chosen_mods(session, args):
    from . import folder
    if args.get("playset") is not None and args.get("mods") is not None:
        raise ToolError("give mods or playset, not both", {"field": "mods"})
    mods = folder.playset_mods(session.cfg.user_dir, args["playset"]) if args.get("playset") else args.get("mods")
    if mods is None:
        return None
    from ..telemetry import modgen, playset
    helper = modgen.mod_dir(session.cfg.user_dir)
    if playset.ENTRY in playset.status(session.cfg.user_dir)["enabled_mods"] and helper not in mods:
        mods = list(mods) + [helper]
    for mod in mods:
        if not os.path.isfile(os.path.join(mod, "descriptor.mod")):
            raise ToolError(f"{mod} is no mod folder: it has no descriptor.mod.", {"field": "mods"})
    return mods


class Opening:
    """The wait for the main menu or the campaign, on its own thread. Agents often stop waiting for an answer after
    a minute, and a start can take far longer. So a call answers after a while with how far the start is, and the
    next call goes on waiting for the same start."""

    def __init__(self, game, args):
        self.args, self.began = args, time.monotonic()
        self.done, self.told = threading.Event(), False
        self.text, self.screen, self.failure = "the hidden game starts", None, None
        self._game = game
        threading.Thread(target=self._wait, daemon=True, name="hidden game start").start()

    def _wait(self):
        game, args = self._game, self.args
        try:
            if args["wait_menu"] or args.get("country"):
                self.screen = game.wait_start(args["timeout_s"], args.get("country"), self._report)
            else:
                game.ready(args["timeout_s"], self._report)
                self.screen = "loading"
        except BaseException as exc:
            if not isinstance(exc, ToolError):
                log.exception("the hidden start failed")
            self.failure = exc
            game.reason = game.reason or str(exc)
            game._end()
        finally:
            self.done.set()

    def _report(self, text):
        self.text = text

    def seconds(self):
        return int(time.monotonic() - self.began)

    def state(self):
        return {"starting": True, "progress": self.text, "seconds": self.seconds(),
                "next": "The start goes on. Call hoi4_launch again with the same arguments to wait for it, or "
                        "hoi4_status to ask how far it is. hoi4_shutdown with force=true ends it."}


def check_open(session, name):
    """While a hidden game starts, only the tools that ask for it or end it work."""
    game = of(session)
    opening = game.opening if game else None
    if opening and not opening.done.is_set() and name not in ("hoi4_launch", "hoi4_status", "hoi4_shutdown",
                                                              "hoi4_logs", "hoi4_prepare"):
        raise ToolError(f"The hidden game is still starting, {opening.seconds()} seconds so far: {opening.text}.",
                        dict(opening.state(), error="still_starting"))


def _failed(exc):
    """The error of a start that did not work: why, that nothing visible was started, and to ask the person."""
    if not isinstance(exc, ToolError):
        return exc
    details = dict(exc.details or {}, hidden=True, nothing_visible_was_started=True)
    return ToolError(str(exc) if "visible=true" in str(exc) else f"{exc} {VISIBLE_HINT}", details)


def _await(session, game):
    """Wait for the start as long as a client surely listens. Returns (summary, data)."""
    opening = game.opening
    end = time.monotonic() + float(settings(session.cfg)["answer_seconds"])
    while not opening.done.wait(0.5) and time.monotonic() < end:
        session.check_cancel()
        session.report(f"{opening.text} ({opening.seconds()} s)")
    if not opening.done.is_set():
        return (f"The hidden game is still starting, {opening.seconds()} seconds so far: {opening.text}. Call "
                "hoi4_launch again to go on waiting.",
                dict(opening.state(), hidden=True, pid=game.identity.pid, screen="starting"))
    opening.told = True
    if opening.failure:
        settle(session)
        raise _failed(opening.failure) from opening.failure
    return _opened(session, game)


def open_game(session, args):
    """hoi4_launch without visible=true. Returns (summary, data). Never ends in a visible game."""
    from ..game import gamemode, process
    for name, why in NOT_HIDDEN.items():
        if why and args.get(name):
            raise ToolError(f"{why} {VISIBLE_HINT}", {"error": "needs_visible_game", "field": name,
                                                      "ask_person_first": True})
    failed, session.hidden_failed = getattr(session, "hidden_failed", None), None
    if failed:
        raise _failed(failed) from failed
    game = of(session)
    closed = None
    if game:
        if not args["restart"]:
            if game.opening and not game.opening.told:
                return _await(session, game)
            return "A hidden game of this server is already running. Nothing was launched.", {
                "already_running": True, "hidden": True, "pids": [game.identity.pid]}
        closed = close(session)
    elif session.window.find():
        raise ToolError("This session works on a visible game. Close it with hoi4_shutdown before a hidden start.",
                        {"error": "visible_game_open"})
    mods = _chosen_mods(session, args)
    if session.mode == "campaign":
        from ..tools.session_tools import _validate_campaign_playset
        if mods:
            raise ToolError("A campaign plays vanilla or the reviewed telemetry mod only.",
                            {"error": "campaign_mods_unreviewed"})
        if mods is None:
            _validate_campaign_playset(session.cfg)
    extra = [a for a in session.cfg["launch"]["debug_args" if args["debug"] else "args"]
             if not str(a).lower().startswith(("-windowed", "-width", "-height", "-userdir"))]
    if session.mode == "campaign":
        session.play_policy.validate_launch_arguments(extra)
    game = HiddenGame(session.cfg, session.mode == "test")
    game.busy = lambda: (getattr(session, "calls_running", 0) > 0 or not game.opening or not game.opening.done.is_set()
                         or (session.clock is not None and not session.clock.done.is_set()))
    try:
        game.cleaned, game.closed_before = game.start(extra, mods, args.get("country")), closed
        _enter(session, game)
        gamemode.begin_run(session)
        session.logs.mark("launch", ("error", "game", "system", "setup"))
        from ..perception import uiprofile
        uiprofile.ensure(session)
        session.started_as = args.get("country") or getattr(session, "started_as", None)
        game.opening = Opening(game, args)
    except BaseException as exc:
        if of(session):
            close(session, force=True)
        else:
            game._end()
        raise _failed(exc) from exc
    return _await(session, game)


def _opened(session, game):
    """What hoi4_launch says once the game stands in its menu or in the campaign."""
    from ..game import process
    from ..perception import uiprofile
    opening, profile = game.opening, uiprofile.ensure(session)
    minutes, country = settings(session.cfg)["idle_minutes"], opening.args.get("country")
    data = {"hidden": True, "pid": game.identity.pid, "screen": opening.screen, "debug": opening.args["debug"],
            "test_mode": game.test, "mods": game.folder.record.get("mods"),
            "game_version": game.layout.game_version, "seconds": opening.seconds(),
            "ui_profile": "vanilla" if profile.is_vanilla else profile.summary(), "notes": game.notes,
            "tell_the_person": "A hidden game now runs on this computer. It uses memory and processor time, shows no "
                               "window and makes no sound. It ends with hoi4_shutdown, with this server"
                               + (f", after {minutes:g} minutes without a tool call" if minutes else "")
                               + ", or with the command hoi4-live stop."}
    other = [p for p in process.running_pids(session.cfg["window"]["process_name"]) if p != game.identity.pid]
    if other:
        data["other_games"] = {"pids": other, "note": "left alone. All tools work on the hidden game."}
    if game.closed_before:
        data["closed_before"] = game.closed_before
    if game.cleaned:
        data["leftovers_removed"] = game.cleaned
    if country:
        clock = game.clock()
        data.update(date=clock["hoi4"], player=clock["player"])
        if clock["player"] != country:
            data["player_differs"] = (f"You asked for {country}. The game plays {clock['player']}: {country} is no country "
                                      "of this start, or the mod changes the country at the beginning.")
    return f"HOI4 runs hidden (pid {game.identity.pid}), {opening.screen} after {data['seconds']} s", data


def shut_down(session, args):
    report = close(session, force=args["force"])
    return "hidden game closed", dict(report, hidden=True)


def describe(game):
    clock = {}
    with contextlib.suppress(ToolError):
        if not game.opening or game.opening.done.is_set():
            now = game.clock()
            clock = {"date": now["hoi4"], "player": now["player"], "paused": now["paused"]}
    return {**clock, "pid": game.identity.pid, "folder": str(game.folder.path), "test_mode": game.test,
            "mods": game.folder.record.get("mods"), "idle_minutes": game.settings["idle_minutes"],
            **(game.opening.state() if game.opening and not game.opening.done.is_set() else {}),
            "stop": "hoi4_shutdown, or hoi4-live stop"}


__all__ = ["Frame", "HiddenCapturer", "HiddenInput", "HiddenPlatform", "HiddenWindow", "close", "default_here",
           "open_game", "settle", "shut_down", "touch", "HiddenError"]
