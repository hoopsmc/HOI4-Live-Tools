"""One hidden game from its start to its end."""

import contextlib
import logging
import os
import re
import secrets
import struct
import threading
import time
from pathlib import Path

from .. import config, game_calendar
from ..errors import ToolError
from . import Hidden
from . import layout as layouts
from .controls import Controls
from .folder import RECORD, RunFolder, find_save, root, runs
from .host import ENDED, HiddenError, Pipe, Process, module_path

log = logging.getLogger("hoi4_live.hidden")

# A start or a load is given up after its time only when the game has not moved for this long.
STILL_SECONDS = 180
# What the game counts from: this many hours before the first hour of year 0.
CALENDAR_START = 43_800_000
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
LOADING = {"bg_load_screen", "bg_load_screen2"}
MAIN_MENU = "single_player_button"


def settings(cfg):
    return dict(config.DEFAULTS["hidden"], **(cfg.data.get("hidden") or {}))


def date_of(raw):
    """The game's hour number as the date the other tools use."""
    days, hour = divmod(raw - CALENDAR_START, 24)
    year, rest = divmod(days, 365)
    if not 1 <= year <= 9999:
        raise HiddenError("the date of the game cannot be read", "torn_read")
    month = next(m for m in range(12, 0, -1) if game_calendar.DAYS_BEFORE_MONTH[m - 1] <= rest)
    day = rest - game_calendar.DAYS_BEFORE_MONTH[month - 1] + 1
    hour += 1
    return {"year": year, "month": month, "day": day, "hour": hour, "raw": raw,
            "text": f"{hour}:00, {day} {MONTHS[month - 1]}, {year}",
            "iso": f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:00", "hoi4": f"{year}.{month}.{day}.{hour}"}


def same_process(owner):
    """True while the noted process still runs. A process number alone may have a new owner."""
    from .. import platform
    try:
        found = platform.current().capture_process_identity(owner["pid"])
        return found.creation_time == owner["created"]
    except Exception:
        return False


def identity_of(pid):
    from .. import platform
    return platform.current().capture_process_identity(pid)


def remove(folder, logs=None, seconds=8):
    """Take a private folder away. Windows lets go of a file only a moment after its program ended. Returns the
    saves it kept, or None when the folder could not be removed."""
    end = time.monotonic() + seconds
    while True:
        try:
            return folder.remove(logs)
        except OSError as exc:
            if time.monotonic() > end:
                log.warning("the folder %s could not be removed: %s", folder.path, exc)
                return None
            time.sleep(0.5)


def clean_up(cfg, keep_logs_in=None):
    """Remove what a crashed server left: its game, if Windows did not end it already, and its folder."""
    from .. import platform
    removed = []
    for folder in runs(root(cfg)):
        record = folder.record
        if record.get("server") and same_process(record["server"]):
            continue
        if not record and time.time() - os.path.getmtime(folder.path) < 600:
            continue
        game = record.get("game")
        try:
            if game and same_process(game):
                platform.current().terminate(game["pid"])
                time.sleep(2)
        except OSError as exc:
            log.warning("the leftover game %s could not be ended: %s", game["pid"], exc)
            continue
        if remove(folder, keep_logs_in) is not None:
            removed.append(folder.path.name)
    return removed


class Patience:
    """How long to wait for a start or a load. On a busy computer both can take many times as long as usual, so the
    time alone ends nothing: as long as the game writes its logs or its memory changes, the wait goes on. An ended
    game is noticed by `HiddenGame.need`, not here."""

    def __init__(self, game, seconds):
        self.game, self.end = game, time.monotonic() + seconds
        self.moved, self.seen = time.monotonic(), None

    def _signs(self):
        size = 0
        for path in (self.game.folder.profile / "logs").glob("*.log"):
            with contextlib.suppress(OSError):
                size += path.stat().st_size
        return size, self.game.process.memory()

    def over(self):
        now, signs = time.monotonic(), self._signs()
        if self.seen is None or signs[0] != self.seen[0] or abs(signs[1] - self.seen[1]) >= 2:
            self.seen, self.moved = signs, now
        return now > self.end and now - self.moved > STILL_SECONDS

    def progress(self):
        size, memory = self.seen or self._signs()
        return f"{memory / 1024:.1f} GB of memory, {size // 1024} KB of logs"


class HiddenGame(Hidden):
    def __init__(self, cfg, test, module=None, layout=None, program="hoi4.exe"):
        self.cfg, self.test = cfg, bool(test)
        self.settings = settings(cfg)
        self.size = tuple(int(n) for n in self.settings["size"])
        self._module, self._given_layout, self._program = module, layout, program
        self.process = self.pipe = self.controls = self.folder = self.identity = None
        self.closed, self.reason, self.base = False, None, 0
        self.messages = []
        self._steps = threading.RLock()
        self._holds = 0
        self.last_used = time.monotonic()
        self.opening = self.cleaned = self.closed_before = None
        self.busy = lambda: False

    # ------------------------------------------------------------------ start
    def prepare(self, mods=None):
        """Everything that can refuse, before anything starts."""
        from ..game import process
        from . import windows_api
        cfg = self.cfg
        if not cfg.game_dir or not (Path(cfg.game_dir) / self._program).is_file():
            raise ToolError("Hearts of Iron IV was not found in any Steam library. Set game_dir in config.json to the "
                            "folder with hoi4.exe.", {"error": "game_not_found"})
        version = process.game_version(cfg.game_dir)[0]
        self.layout = self._given_layout or layouts.for_executable(Path(cfg.game_dir) / self._program, version)
        self._module = self._module or module_path()
        need = self.settings["memory_to_start_gb"]
        playset = (process.playset(cfg.user_dir) or {}).get("enabled_mods") if mods is None else mods
        if need == "auto":
            need = 8 if playset else 5
        free = windows_api.free_gigabytes()
        if free < need:
            raise ToolError(f"Too little memory for a hidden game: {free:.1f} GB are free, {need} GB are needed. Close "
                            "other programs, or change hidden.memory_to_start_gb in config.json.",
                            {"error": "too_little_memory", "free_gb": round(free, 1), "needed_gb": need})
        self.notes = []
        if not process.steam_processes():
            self.notes.append("Steam is not running. The game starts without it, but it can lack your DLC.")

    def start(self, arguments=(), mods=None, country=None):
        """Lay out the private folder and start the game on its own desktop."""
        cleaned = clean_up(self.cfg)
        self.prepare(mods)
        mine = identity_of(os.getpid())
        self.folder = RunFolder(root(self.cfg))
        try:
            self.folder.build(self.cfg.game_dir, self.cfg.user_dir, self._module, mods, self.size,
                              {"pid": mine.pid, "created": mine.creation_time}, self._program)
            self._launch(arguments, country)
        except BaseException:
            self._end()
            raise
        return cleaned

    def _launch(self, arguments, country):
        from ..game.process import launch_env
        token, name = secrets.token_hex(32), f"hoi4-live-{secrets.token_hex(16)}"
        env = launch_env()
        for key in [k for k in env if k.upper().endswith(("_API_KEY", "_TOKEN")) or k.startswith("HOI4_LIVE")]:
            del env[key]
        env.update(LOCALAPPDATA=str(self.folder.local), SDL_AUDIODRIVER="dummy", HOI4_LIVE_HIDDEN_PIPE=name,
                   HOI4_LIVE_HIDDEN_TOKEN=token, HOI4_LIVE_HIDDEN_SERVER=str(os.getpid()),
                   HOI4_LIVE_HIDDEN_TEST="1" if self.test else "0", HOI4_LIVE_HIDDEN_FOLDER=str(self.folder.path))
        line = ["-nofilewatcher", "-windowed", f"-width={self.size[0]}", f"-height={self.size[1]}", *arguments]
        if country:
            line.append("-start_tag=" + country)
        cores = self.settings["cores"]
        cores = max(2, (os.cpu_count() or 4) // 2) if cores == "auto" else int(cores)
        self.process = Process(self.folder.game / self._program, line, env, self.folder.game, cores)
        self.identity = identity_of(self.process.pid)
        self.folder.note(game={"pid": self.identity.pid, "created": self.identity.creation_time})
        self.pipe = Pipe(name, token, self.process, self.folder.game / "xinput1_3.dll")
        threading.Thread(target=self._watch, daemon=True, name="hidden game watch").start()

    def ready(self, seconds, report=lambda text: None):
        """Until the module answers and the game draws."""
        patience = Patience(self, seconds)
        greeting = self.pipe.connect(max(seconds, 600))
        self.base = int(greeting["base"], 16)
        self.controls = Controls(self)

        def until(what, done):
            while not self._answers(done):
                self.need()
                if patience.over():
                    raise HiddenError(f"The hidden game had no {what} within {seconds} seconds." + self._heard(),
                                      "start_timeout")
                report(f"waiting for the {what} of the hidden game, {patience.progress()}")
                time.sleep(0.5)
        until("window", lambda: self.info()["window"] == "1")
        self.ask("ready")
        until("picture", lambda: int(self.info()["frames"]) > 30)
        info = self.info()
        self.size = int(info["width"]), int(info["height"])

    def _answers(self, question):
        """A yes or no while the game may be too busy to answer."""
        try:
            return question()
        except HiddenError as exc:
            if exc.code == "no_answer":
                return False
            raise

    def wait_start(self, seconds, country, report=lambda text: None):
        """Until the main menu, or the campaign when the start names a country."""
        patience = Patience(self, seconds)
        self.ready(seconds, report)
        if country:
            self.wait_loaded(seconds, report)
            self.pause(True)
            return "map"
        quiet = 0
        while not patience.over():
            self.need()
            report(f"the hidden game is loading, {patience.progress()}")
            if self._answers(lambda: self.info()["state"] == "menu"):
                with contextlib.suppress(HiddenError):
                    names = self.controls.names()
                    if not names & LOADING:
                        if self.controls.shows(MAIN_MENU, "sp_new_button"):
                            self.frames(20)
                            return "main_menu"
                        # A mod may bring a main menu of its own. It counts once it stands still with buttons.
                        quiet = quiet + 1 if sum(n.button() for n in self.controls.visible()) > 2 else 0
                        if quiet > 10:
                            return "main_menu"
            time.sleep(2)
        raise HiddenError(f"The hidden game did not reach its main menu within {seconds} seconds." + self._heard(),
                          "start_timeout")

    # ------------------------------------------------------------------ life
    def alive(self):
        return bool(self.process) and not self.closed and self.process.alive()

    def need(self):
        if not self.alive():
            code = self.process.code() if self.process else None
            raise HiddenError((self.reason or f"{ENDED[0].upper()}{ENDED[1:]}" +
                               (f" with code {code:#x}" if code else "")) + "." + self._heard(), "game_ended",
                              exit_code=code)

    def _heard(self):
        """What the game said in message boxes that nobody saw."""
        with contextlib.suppress(ToolError):
            self.messages += [line for line in self.pipe.ask("news", 5).split("\n") if line]
        return " The game said: " + " | ".join(self.messages[-5:]) if self.messages else ""

    def _watch(self):
        """Ends the game when it would harm the person's work, or when nobody uses it any more."""
        from . import windows_api
        low = 0
        while self.alive():
            low = low + 1 if windows_api.free_gigabytes() < float(self.settings["memory_floor_gb"]) else 0
            if self.busy():
                self.last_used = time.monotonic()
            minutes = float(self.settings["idle_minutes"])
            if low >= 3:
                self._stop("The hidden game was closed because the computer ran out of memory")
            elif minutes and time.monotonic() - self.last_used > minutes * 60:
                self._save_quietly()
                self._stop(f"The hidden game was closed after {minutes:g} minutes without a tool call")
            time.sleep(1)

    def _save_quietly(self):
        with contextlib.suppress(ToolError, OSError):
            if self.state() == "campaign":
                self.pause(True)
                self.save("hoi4live_idle")

    def _stop(self, reason):
        log.warning("%s", reason)
        self.reason = reason
        self._end()

    def _end(self):
        """End the process and take the folder away. Safe to call twice."""
        self.closed = True
        if self.pipe:
            self.pipe.close()
        if self.process:
            self.process.close()
        kept = []
        if self.folder:
            logs = Path(self.cfg.artifacts_dir) / "hidden" / self.folder.path.name
            kept += remove(self.folder, logs) or []
        return kept

    def close(self, force=False):
        """Quit through the game's own menu, else end the process. Returns how it went and the kept saves."""
        how = "ended"
        if self.alive() and not force:
            try:
                with self._steps:
                    self._quit()
                if self.process.wait(60):
                    how = "menu"
            except ToolError as exc:
                if exc.details.get("error") == "game_ended":
                    how = "menu"
                else:
                    log.warning("the hidden game did not quit through its menu: %s", exc)
        return {"exited": True, "by": how, "saves": self._end()}

    def _quit(self):
        if self.state() == "campaign":
            self._pause_menu()
            self.controls.press("menu_quit_button", "ingamemenu")
        else:
            if not self.controls.shows("exit_button"):
                self.key("esc")
                self.controls.wait("exit_button")
            self.controls.press("exit_button")
        self._accept(8)

    # ------------------------------------------------------------------ module
    def ask(self, line, seconds=130):
        return self.pipe.ask(line, seconds)

    def info(self):
        return dict(part.split("=", 1) for part in self.ask("info", 20).split())

    def state(self):
        """starting, menu, campaign or refused (a multiplayer session or one that cannot be told)."""
        return self.info()["state"]

    @contextlib.contextmanager
    def held(self):
        """The game stands still inside this block, so that several reads show one moment."""
        with self._steps:
            if not self._holds:
                self.ask("hold 15000")
            self._holds += 1
            try:
                yield
            finally:
                self._holds -= 1
                if not self._holds:
                    self.ask("free")

    def at(self, name):
        return self.base + getattr(self.layout, name)

    def frames(self, count=2, seconds=60):
        """Until the game has drawn this many more pictures."""
        first, end = int(self.info()["frames"]), time.monotonic() + seconds
        while int(self.info()["frames"]) < first + count:
            self.need()
            if time.monotonic() > end:
                raise HiddenError("the hidden game draws nothing at the moment, it may be loading", "busy")
            time.sleep(0.01)

    # ------------------------------------------------------------------ pointer and keys
    def point(self, x, y):
        self.ask(f"point {int(x)} {int(y)}")

    def click(self, x, y, button="left"):
        with self._steps:
            self.point(x, y)
            self.frames(2)
            self.ask(f"button {button} down")
            self.frames(3)
            self.ask(f"button {button} up")
            self.frames(3)

    def wheel(self, x, y, turns):
        """Positive turns go up."""
        with self._steps:
            self.point(x, y)
            self.frames(2)
            while turns:
                part = max(-10, min(10, turns))
                self.ask(f"wheel {part}")
                self.frames(2)
                turns -= part

    def key(self, name):
        with self._steps:
            self.ask(f"key {name} down")
            self.frames(2)
            self.ask(f"key {name} up")
            self.frames(2)

    def write(self, text):
        for start in range(0, len(text), 100):
            self.ask("type " + text[start:start + 100])
            self.frames(2)

    # ------------------------------------------------------------------ clock
    def _object(self, name):
        address = self.process.pointer(self.at(name))
        if not address:
            raise HiddenError("no campaign is loaded", "no_campaign")
        return address

    def _campaign(self):
        """The game state and the screen of a loaded campaign."""
        state, screen = self._object("game_state"), self._object("idler")
        if self.process.pointer(screen) != self.at("ingame_idler_type"):
            raise HiddenError("no campaign is loaded", "no_campaign")
        return state, screen

    def clock(self):
        """Date, run state, speed and player, from the memory of the game."""
        for attempt in range(5):
            try:
                state, screen = self._campaign()
                date = date_of(self.process.integer(state + self.layout.state_date))
                paused = self.process.byte(screen + self.layout.idler_paused)
                speed = self.process.integer(state + self.layout.state_speed)
                player = self._tag(self.process.integer(state + self.layout.state_player))
                if paused in (0, 1) and 0 <= speed <= 4:
                    return dict(date, paused=bool(paused), speed=speed + 1, player=player)
            except HiddenError as exc:
                if exc.code != "torn_read" or attempt == 4:
                    raise
            time.sleep(0.1)
        raise HiddenError("the clock of the game cannot be read", "torn_read")

    def _tag(self, index):
        data, _, count = struct.unpack("<Qii", self.process.read(self.process.pointer(self.at("tag_table")), 16))
        if not 0 < index < min(count, 4096):
            raise HiddenError("the player's country cannot be read", "torn_read")
        tag = self.process.text(data + index * self.layout.tag_stride, 16)
        if not re.fullmatch(r"[A-Z][A-Z0-9]{2}", tag):
            raise HiddenError("the player's country cannot be read", "torn_read")
        return tag

    def pause(self, on=True):
        self.ask("pause " + ("on" if on else "off"))
        return self.clock()

    def run(self, hours):
        """Start the clock. The module stops it after this many hours."""
        self.ask(f"run {int(hours)}")

    def speed(self, wanted):
        """The speed through the game's own button."""
        end = time.monotonic() + 12
        while self.clock()["speed"] != wanted:
            if time.monotonic() > end:
                raise HiddenError(f"the speed stayed at {self.clock()['speed']}", "not_done")
            self.controls.press(f"button_speedstep{wanted}", "topbar")
            self.frames(3)
        return wanted

    # ------------------------------------------------------------------ console
    def console(self, line):
        """One console line. Only in test mode: this side and the module both refuse otherwise."""
        if not self.test:
            raise HiddenError("The console is for test mode, which is chosen when the server starts.",
                              "test_mode_required")
        line = " ".join(line.split())
        try:
            return self.ask("console " + line)
        except HiddenError as exc:
            if exc.code == "refused":
                raise HiddenError(f"The game refused \"{line[:80]}\": {str(exc).partition(': ')[2] or 'no reason'}",
                                  "console_refused", command=line)
            raise

    # ------------------------------------------------------------------ menus
    def _pause_menu(self):
        if not self.controls.shows("ingamemenu"):
            self.controls.press("menu_button", "topbar")
            self.controls.wait("ingamemenu")

    def _close_menu(self):
        for _ in range(4):
            self.controls.read()
            hit = [n for n in self.controls.visible() if n.called("menu_close_button") or
                   (n.called("cancel") and (n.inside("ingamemenu_save") or n.inside("ingamemenu_load")))]
            if not hit:
                return
            self.controls.press_node(hit[0])
            self.frames(5)

    def _accept(self, seconds):
        """Answer a confirmation with yes, if the game asks for one."""
        end = time.monotonic() + seconds
        while time.monotonic() < end and self.alive():
            self.controls.read()
            hit = [n for n in self.controls.visible() if n.called("accept_button") or n.called("ok_button")]
            if hit:
                text = " ".join(n.text for n in hit[0].parent.children if n.text) if hit[0].parent else ""
                self.controls.press_node(hit[0])
                return text or True
            time.sleep(0.4)
        return None

    def screen(self):
        """The screen in the words of the other tools."""
        state = self.state()
        if state == "campaign":
            shown = self.controls.shows("ingamemenu_load", "ingamemenu_save", "ingamemenu", *LOADING, "topbar")
            return {"ingamemenu_load": "load_screen", "ingamemenu_save": "esc_menu", "ingamemenu": "esc_menu",
                    "topbar": "map", None: "unknown"}.get(shown, "loading")
        if state == "menu":
            shown = self.controls.shows(*LOADING, "gamesetup_load", "gamesetup_scenario_window",
                                        "gamesetup_interesting_countries_window", "play_button", "sp_new_button",
                                        MAIN_MENU)
            return {"gamesetup_load": "load_screen", "gamesetup_scenario_window": "select_scenario",
                    "gamesetup_interesting_countries_window": "select_country", "play_button": "ready",
                    "sp_new_button": "single_player_menu", MAIN_MENU: "main_menu", None: "unknown"}.get(shown, "loading")
        return "loading" if state == "starting" else "unknown"

    # ------------------------------------------------------------------ loading
    def _session_marks(self):
        """Objects that every newly loaded session replaces."""
        marks = []
        for name in ("idler", "game_state"):
            try:
                marks.append(self.process.pointer(self.at(name)))
            except HiddenError:
                marks.append(None)
        try:
            app = self.process.pointer(marks[0] + self.layout.idler_application)
            session = self.process.pointer(app + self.layout.application_session)
            marks += [session, self.process.pointer(session + self.layout.session_server)]
        except (HiddenError, TypeError):
            marks += [None, None]
        return tuple(marks)

    def wait_loaded(self, seconds, report=lambda text: None, before=None, want=None):
        """Until a campaign stands on the screen: single player, no loading screen, the top bar there, pictures
        coming. `before`: the marks of the old session, which must have changed or given way to a loading screen.
        `want`: (date, country) of the save. Returns what was seen."""
        patience, began, blocked = Patience(self, seconds), before is None, "it has not begun"
        while not patience.over():
            self.need()
            report(f"the hidden game is loading, {patience.progress()}" if began else "waiting for the load to begin")
            try:
                state, names = self.info()["state"], self.controls.names()
                loading = bool(names & LOADING) or "Loading savegame" in names
                began = began or loading or state != "campaign" or self._session_marks() != before
                blocked = ("it has not begun" if not began else "the loading screen" if loading else
                           "no campaign yet" if state != "campaign" else
                           "the top bar is missing" if self.controls.shows(*LOADING, "topbar") != "topbar" else "")
                if not blocked:
                    now = self.clock()
                    if want and (now["hoi4"], now["player"]) != want:
                        blocked = f"the game shows {now['hoi4']} as {now['player']}, the save is {want[0]} as {want[1]}"
                    else:
                        self.frames(20, 30)
                        return dict(now, load_began=began)
            except HiddenError as exc:
                if exc.code in ("game_ended", "module_silent"):
                    raise
                blocked = str(exc)
            time.sleep(1 if not began else 2)
        raise HiddenError(f"The campaign did not finish loading within {int(seconds)} seconds: {blocked}.",
                          "load_timeout", waiting_for=blocked)

    def new_game(self, country=None, bookmark=None, start=True, seconds=900, report=lambda text: None):
        """From the main menu into a campaign, with the game's own buttons."""
        controls, steps = self.controls, []

        def press(wanted, inside=None, **how):
            steps.append(controls.press(wanted, inside, **how))

        if self.state() != "menu":
            raise HiddenError("a new game starts from the main menu", "wrong_screen")
        screens = ("gamesetup_scenario_window", "gamesetup_interesting_countries_window", "play_button")
        now = controls.shows(*screens, "sp_new_button", MAIN_MENU)
        if now == MAIN_MENU:
            press(MAIN_MENU)
            now = controls.wait("sp_new_button")
        if now == "sp_new_button":
            press("sp_new_button")
            now = controls.wait(*screens, seconds=90)
        if now == "gamesetup_scenario_window":
            if bookmark:
                press(bookmark, "bookmarks", pattern=True)
            press("select_button", now)
            now = controls.wait(*screens[1:], seconds=60)
        if now == "gamesetup_interesting_countries_window":
            if country:
                try:
                    press(country, now, pattern=True)
                except HiddenError as exc:
                    if exc.code != "control_missing":
                        raise
                    shown = sorted({n.text for n in controls.visible(now) if n.called("country_name") and n.text})
                    raise HiddenError(f"{country} has no name on this screen. It shows {', '.join(shown) or 'none'}. Any "
                                      "other country: hoi4_launch with restart=true and country=\"TAG\".",
                                      "country_not_listed", countries=shown)
            press("select_button", now)
            now = controls.wait("play_button", seconds=60)
        if not now:
            raise HiddenError("This is not the game's own way to a new game. A mod may have its own screen. List its "
                              "controls with hoi4_ui_inspect and press them with hoi4_click.", "unknown_screen")
        if not start:
            return {"prepared": True, "steps": steps}
        press("play_button")
        return {"steps": steps, "map": self.wait_loaded(seconds, report)}

    # ------------------------------------------------------------------ saves
    def save(self, name, seconds=180):
        """Write a save in this game's private folder. Returns (path, how)."""
        path = self.folder.saves / (name + ".hoi4")
        before = self._files()
        if self.test:
            self.console("save " + name)
            how = "console"
        else:
            self._save_in_menu(name)
            how = "menu"
        end, last = time.monotonic() + seconds, None
        while True:
            self.need()
            changed = [p for p, mark in self._files().items() if before.get(p) != mark]
            if changed:
                mark = self._files().get(changed[0])
                if mark == last and mark[0] > 100 and self._unlocked(changed[0]):
                    break
                last = mark
            if time.monotonic() > end:
                raise HiddenError(f"the game wrote no save within {seconds} seconds", "save_failed")
            time.sleep(1)
        # A name that did not reach the field of the save window: the file is the right one, only its name is not.
        if changed[0] != path:
            os.replace(changed[0], path)
        if how == "menu":
            self._close_menu()
        return path, how

    def _files(self):
        found = {}
        for path in self.folder.saves.glob("*.hoi4"):
            with contextlib.suppress(OSError):
                stat = path.stat()
                found[path] = (stat.st_size, stat.st_mtime_ns)
        return found

    @staticmethod
    def _unlocked(path):
        try:
            with open(path, "r+b"):
                return True
        except OSError:
            return False

    def _save_in_menu(self, name):
        self._pause_menu()
        self.controls.press("menu_save_button", "ingamemenu")
        self.controls.wait("ingamemenu_save")
        self.controls.press("game_name", "ingamemenu_save")
        self.key("end")
        for _ in range(60):
            self.ask("key backspace down")
            self.ask("key backspace up")
        self.frames(5)
        self.write(name)
        self.controls.press("save", "ingamemenu_save")
        self._accept(3)

    def load(self, name, seconds=900, report=lambda text: None):
        """Load a save with the game's own window and prove it: a new session, the save's date and country."""
        from ..state.savefile import SaveFile
        source = find_save(self.cfg, name, self.folder)
        if not source:
            raise HiddenError(f"there is no save named {name}", "save_missing")
        written = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(source.stat().st_mtime))
        path = source if source.parent == self.folder.saves else self.folder.copy_save_in(source)
        name = path.stem
        with SaveFile(str(path), use_cache=False) as file:
            header = file.header()
        want = (".".join(str(int(n)) for n in header["date"].split(".")[:4]), header["player"])
        controls = self.controls
        if self.state() == "campaign":
            self.pause(True)
            self._pause_menu()
            controls.press("menu_load_button", "ingamemenu")
            window, button = "ingamemenu_load", "load"
        else:
            if controls.shows("gamesetup_load", MAIN_MENU) == MAIN_MENU:
                controls.press(MAIN_MENU)
            if controls.wait("sp_load_button", "gamesetup_load") == "sp_load_button":
                controls.press("sp_load_button")
            window, button = "gamesetup_load", None
        controls.wait(window, seconds=60)
        self._pick_save(name, window)
        before, started = self._session_marks(), time.monotonic()
        try:
            if button:
                controls.press(button, window)
            else:
                controls.press(controls.wait("play_button", "load_button"))
        except HiddenError as exc:
            # The press went in, and the game draws nothing while it reads the save.
            if exc.code not in ("busy", "no_answer"):
                raise
        seen = self.wait_loaded(seconds, report, before, want)
        return {"clock": seen, "date": want[0], "player": want[1], "seconds": round(time.monotonic() - started, 1),
                "folder": str(source.parent), "written": written}

    def _pick_save(self, name, window):
        end = time.monotonic() + 20
        while True:
            rows = [n for n in self.controls.find("name", window) if n.text == name]
            if rows:
                self.controls.press_node(rows[0])
                self.frames(5)
                return
            if time.monotonic() > end:
                raise HiddenError(f"the save {name} is not in the game's list", "save_missing")
            time.sleep(1)

    def resign(self, seconds=240, report=lambda text: None):
        """Back to the main menu. Progress since the last save is lost."""
        self._pause_menu()
        self.controls.press("menu_resign_button", "ingamemenu")
        self._accept(5)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.need()
            report("returning to the main menu")
            with contextlib.suppress(HiddenError):
                if self.state() == "menu" and self.controls.shows(MAIN_MENU):
                    return
                # The overview at the end of a campaign has one button that leads on.
                out = [n for n in self.controls.visible()
                       if n.button() and n.label in ("exit_button", "quit_button", "close_button", "exit_to_menu_button")]
                if out and self.controls.shows("topbar") is None:
                    self.controls.press_node(out[0])
            time.sleep(2)
        raise HiddenError("the main menu did not come back", "load_timeout")


def listed(cfg):
    """The hidden games that run on this computer, for `hoi4-live status`."""
    return [dict(folder.record, folder=str(folder.path)) for folder in runs(root(cfg))
            if same_process((folder.record.get("game") or {"pid": 0, "created": 0}))]


def stop_all(cfg):
    """End every hidden game of this user, for `hoi4-live stop`. Only games a server noted as its own."""
    from .. import platform
    stopped = []
    for record in listed(cfg):
        platform.current().terminate(record["game"]["pid"])
        stopped.append(record["game"]["pid"])
    if stopped:
        time.sleep(3)
    clean_up(cfg)
    return stopped


__all__ = ["HiddenGame", "clean_up", "date_of", "listed", "settings", "stop_all", "RECORD"]
