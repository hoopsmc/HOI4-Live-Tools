#!/usr/bin/env python3
"""Prove hidden play on this computer, through the tools of an installed Live Tools.

    python scripts/hidden_check.py --prefix <installed folder> [--mod <mod folder>] [--event <event id>]

It talks to the installed server over MCP, as an agent does, and never asks for a visible game. The runs:

1. the base game, without test mode: start, new game, controls, ten days, save, load, ten days, close
2. test mode, with the mod when one is given: the same, with an event from the console. With --tag it goes straight into
   a new game as that country
3. only with --own: a start without a single argument, which takes the playset of the launcher

--panels also reads a menu and the research panel from the picture of the game.

After every step it compares the desktop of the person with its state before: the foreground window, the pointer, the
windows that are visible, and the number Windows counts up with every change of the clipboard. A change counts as a
fault only when a program of this check made it: a window of the game, of the server or of a child of either.
Somebody may work on the computer meanwhile. Each moved pointer and each new window of others is listed in `seen`.

The result is one JSON object on stdout, and the exit code is 0 only when every step passed.
"""

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mcp_client import McpClient  # noqa: E402

# ---------------------------------------------------------------------- the desktop of the person
class Desktop:
    """What is on the input desktop, read a few times a second, and who made it."""

    def __init__(self, root_pid):
        from ctypes import wintypes as W
        self.W, self.root = W, root_pid
        self.user, self.kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        self.user.GetForegroundWindow.restype = W.HWND
        self.user.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
        self.user.IsWindowVisible.argtypes = [W.HWND]
        self.user.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
        self.each = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        self.user.EnumWindows.argtypes = [self.each, W.LPARAM]
        self.kernel.CreateToolhelp32Snapshot.restype = W.HANDLE
        self.kernel.OpenProcess.restype = W.HANDLE
        self.ours, self.faults, self.seen = {root_pid: self._born(root_pid)}, [], []
        self.last = self.state()
        self._end = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def _born(self, pid):
        """When the process with this number started, or None when there is none."""
        W = self.W
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        times = [W.FILETIME() for _ in range(4)]
        known = self.kernel.GetProcessTimes(W.HANDLE(handle), *(ctypes.byref(t) for t in times))
        self.kernel.CloseHandle(W.HANDLE(handle))
        return (times[0].dwHighDateTime << 32 | times[0].dwLowDateTime) if known else None

    def _parents(self):
        W = self.W

        class Entry(ctypes.Structure):
            _fields_ = [("size", W.DWORD), ("usage", W.DWORD), ("pid", W.DWORD), ("heap", ctypes.c_size_t),
                        ("module", W.DWORD), ("threads", W.DWORD), ("parent", W.DWORD), ("priority", W.LONG),
                        ("flags", W.DWORD), ("exe", W.WCHAR * 260)]
        snapshot = self.kernel.CreateToolhelp32Snapshot(2, 0)
        entry, parents = Entry(size=ctypes.sizeof(Entry)), {}
        more = self.kernel.Process32FirstW(W.HANDLE(snapshot), ctypes.byref(entry))
        while more:
            parents[entry.pid] = entry.parent
            more = self.kernel.Process32NextW(W.HANDLE(snapshot), ctypes.byref(entry))
        self.kernel.CloseHandle(W.HANDLE(snapshot))
        return parents

    def _family(self):
        """The processes of this check: the server and everything below it, each with its start. Windows gives the
        number of an ended process to the next one, so a number alone would count programs of the person as ours."""
        parents, grown = self._parents(), True
        while grown:
            grown = False
            for pid, parent in parents.items():
                if parent not in self.ours or pid == parent:
                    continue
                born, now = self._born(pid), self._born(parent)
                if born is None or self.ours.get(pid) == born or born < (self.ours[parent] or 0):
                    continue
                if now not in (None, self.ours[parent]) and born >= now:
                    continue                        # a child of the program that has the number today
                self.ours[pid], grown = born, True

    def _is_ours(self, pid):
        return pid in self.ours and self._born(pid) in (None, self.ours[pid])

    def _owner(self, window):
        pid = self.W.DWORD()
        self.user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value

    def state(self):
        point, windows = self.W.POINT(), {}
        self.user.GetCursorPos(ctypes.byref(point))

        @self.each
        def one(window, _):
            if self.user.IsWindowVisible(window):
                windows[window] = self._owner(window)
            return True
        self.user.EnumWindows(one, 0)
        front = self.user.GetForegroundWindow()
        return {"foreground": front, "foreground_pid": self._owner(front) if front else 0,
                "pointer": [point.x, point.y], "windows": windows,
                "clipboard": self.user.GetClipboardSequenceNumber()}

    def _look(self):
        now, before = self.state(), self.last
        self._family()
        self.last = now
        when = time.strftime("%H:%M:%S")
        for window, pid in now["windows"].items():
            if window not in before["windows"] and self._is_ours(pid):
                self.faults.append(f"{when} a window of process {pid} became visible")
        if now["foreground"] != before["foreground"]:
            if self._is_ours(now["foreground_pid"]):
                self.faults.append(f"{when} a window of process {now['foreground_pid']} came to the front")
            else:
                self.seen.append(f"{when} the person changed the foreground window")
        if now["clipboard"] != before["clipboard"]:
            owner = self._owner(self.user.GetClipboardOwner() or 0)
            (self.faults if self._is_ours(owner) else self.seen).append(f"{when} the clipboard changed, by process {owner}")
        if now["pointer"] != before["pointer"] and (not self.seen or "pointer" not in self.seen[-1]):
            self.seen.append(f"{when} the pointer moved")

    def _watch(self):
        while not self._end.wait(0.2):
            with self._lock:
                self._look()

    def check(self):
        """(faults since the last check, what else changed, the state now)"""
        with self._lock:
            self._look()
            faults, self.faults = self.faults, []
            seen, self.seen = self.seen, []
            return faults, seen, {k: self.last[k] for k in ("foreground", "pointer", "clipboard")}

    def close(self):
        self._end.set()
        self._thread.join(2)


# ---------------------------------------------------------------------- one run
class Failed(Exception):
    pass


class Run:
    def __init__(self, name, client, desktop, steps):
        self.name, self.client, self.desktop, self.steps = name, client, desktop, steps

    def call(self, tool, **args):
        answer = self.client.call(tool, args)
        text = answer["content"][0]["text"] if answer.get("content") else ""
        if answer.get("isError"):
            raise Failed(f"{tool}: {text}")
        return dict(answer.get("structuredContent") or {}, _text=text, _content=answer.get("content") or [])

    def step(self, name, work, needed=True):
        """One step. It passes when the work does and the desktop of the person was left alone. After a step that
        was needed and failed the run goes straight to its end."""
        began, entry = time.monotonic(), {"run": self.name, "step": name, "passed": False}
        self.steps.append(entry)
        print(f"{self.name}: {name} ...", file=sys.stderr, flush=True)
        try:
            entry["result"] = work()
            entry["passed"] = True
        except Exception as exc:
            entry["problem"] = f"{type(exc).__name__}: {exc}" if not isinstance(exc, Failed) else str(exc)
        faults, seen, state = self.desktop.check()
        entry.update(seconds=round(time.monotonic() - began, 1), desktop=state)
        if seen:
            entry["seen"] = seen
        if faults:
            entry.update(passed=False, desktop_faults=faults)
        print(f"{self.name}: {name} {'passed' if entry['passed'] else 'FAILED ' + str(entry.get('problem') or faults)}",
              file=sys.stderr, flush=True)
        if needed and "problem" in entry:
            raise Failed(name)
        return entry.get("result")


def want(condition, text):
    if not condition:
        raise Failed(text)


def until(look, good, text, seconds=20):
    """Look again until it is good. A busy game needs more than a moment to draw."""
    end = time.monotonic() + seconds
    while True:
        found = look()
        if good(found):
            return found
        want(time.monotonic() < end, text)
        time.sleep(0.5)


def days_between(first, last):
    """Game days between two dates as the game writes them. Its years have 365 days."""
    def number(text):
        year, month, day, *hour = [int(n) for n in text.split(".")]
        return year * 365 + sum((31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[:month - 1]) + day \
            + (hour[0] if hour else 0) / 24
    return round(number(last) - number(first), 2)


def settings_of(folder):
    """The sound settings in the private folder of the hidden game."""
    for base, _, files in os.walk(folder):
        if "settings.txt" in files:
            with open(os.path.join(base, "settings.txt"), encoding="utf-8") as stream:
                return stream.read()
    raise Failed("the private folder has no settings.txt")


def play(run, args, mode):
    """Every step of one run. Returns the process id and the private folder of the game."""
    found = {}

    def start():
        extra = {} if run.name == "own" else {"mods": [args.mod] if mode == "test" and args.mod else []}
        if run.name == "test" and args.tag:
            extra["country"] = args.tag
        answers, longest = 0, 0
        while True:
            # A start can take many minutes. Each answer comes within a minute and says how far it is.
            asked = time.monotonic()
            said = run.call("hoi4_launch", **extra)
            longest, answers = max(longest, time.monotonic() - asked), answers + 1
            want(said.get("hidden") is True, "the game did not start hidden")
            found["pid"] = said["pid"]
            if not found.get("folder"):
                found["folder"] = run.call("hoi4_status", look=False)["hidden_game"]["folder"]
            if not said.get("starting"):
                break
            print(f"  {said['seconds']} s: {said['progress']}", file=sys.stderr, flush=True)
        found["start"] = said
        want(longest < 58, f"one answer took {longest:.0f} seconds, longer than some clients wait")
        return {"answers": answers, "longest_answer": round(longest, 1)} | {k: said.get(k) for k in ("pid", "screen", "seconds", "game_version", "mods", "notes", "other_games")}

    def sound():
        text = settings_of(found["folder"])
        lines = [line.strip() for line in text.splitlines() if "volume" in line.lower()]
        want(lines and all(float(line.split("=")[-1]) == 0 for line in lines),
             f"a volume is not zero: {lines}")
        return lines

    def own_playset():
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            documents = os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0])
        path = os.path.join(documents, "Paradox Interactive", "Hearts of Iron IV", "dlc_load.json")
        with open(path, encoding="utf-8-sig") as stream:
            chosen = json.load(stream).get("enabled_mods") or []
        mods = found["start"].get("mods") or []
        want(len(mods) == len(chosen), f"the playset has {len(chosen)} mods, the game loaded {mods}")
        return {"mods": mods}

    def direct_country():
        said = found["start"]
        want(said.get("player") == args.tag, f"asked for {args.tag}, the game plays {said.get('player')}")
        want(said.get("date"), "no date after the start of the campaign")
        return {"date": said["date"], "player": said["player"]}

    def panels():
        run.call("hoi4_click", text="menu_button")
        time.sleep(3)
        listed = [c["text"] for c in run.call("hoi4_ui_inspect", window="ingamemenu")["controls"] if c.get("text")]
        seen = run.call("hoi4_ocr")["_text"].casefold()
        run.call("hoi4_click", text="menu_close_button")
        time.sleep(3)
        both = [text for text in listed if len(text) > 4 and text.casefold() in seen]
        want(len(both) > 1, f"the picture shows none of {listed}")
        research = run.call("hoi4_research", action="slots")
        want(research.get("slots"), "no research slot was read from the picture")
        return {"menu": both, "research": [{k: s.get(k) for k in ("index", "state", "name")} for s in research["slots"]]}

    def new_game():
        chosen = {"country": args.country, "bookmark": args.bookmark}
        said = run.call("hoi4_new_game", **{k: v for k, v in chosen.items() if v})
        want(said.get("date"), "no date after the start of the campaign")
        found["tag"] = run.call("hoi4_status")["hidden_game"].get("player")
        return {"date": said["date"], "player": found["tag"]}

    def controls():
        said = run.call("hoi4_ui_inspect", window="topbar")
        names = [c["name"] for c in said["controls"]]
        want("menu_button" in names, f"the top bar shows {names[:20]}")
        run.call("hoi4_click", text="menu_button")
        opened = until(lambda: run.call("hoi4_ui_inspect", window="ingamemenu")["controls"],
                       lambda found: any(c["name"] == "menu_save_button" for c in found), "the pause menu did not open")
        run.call("hoi4_click", text="menu_close_button")
        until(lambda: run.call("hoi4_status")["screen"], lambda screen: screen == "map", "the pause menu did not close")
        return {"top_bar": len(names), "pause_menu": [c["name"] for c in opened][:12]}

    def event():
        said = run.call("hoi4_fire_event", event=args.event, wait_s=2)
        want(said["popups"], f"no event window after {args.event}: {said.get('response')}")
        answer = run.call("hoi4_popups", action="answer", option=0)
        want(answer.get("closed"), "the event window stayed open")
        return {"title": said["popups"][0].get("title"), "options": [o.get("text") for o in said["popups"][0]["options"]],
                "chosen": answer.get("chosen_text")}

    def ten_days():
        said = run.call("hoi4_time", action="step", days=10, popups="first")
        went = days_between(said["start"], said["end"])
        want(went == 10, f"{went} days went by, from {said['start']} to {said['end']}")
        found["date"] = said["end"]
        return {k: said.get(k) for k in ("start", "end", "wall_seconds")}

    def save():
        said = run.call("hoi4_save", name="hidden_check")
        want(os.path.isfile(said["path"]) and os.path.getsize(said["path"]) > 1000, "the save is not there")
        want(said["date"] == found["date"], f"the save is of {said['date']}, the game stood at {found['date']}")
        found["save"] = os.path.splitext(os.path.basename(said["path"]))[0]
        found["saved"] = said["date"], said["player"]
        return {k: said.get(k) for k in ("method", "date", "player")}

    def load():
        # The date must be another one before the load, or a load that never happened would look right.
        run.call("hoi4_time", action="step", days=2, popups="first")
        said = run.call("hoi4_load", save=found["save"])
        want(said.get("load_seen_to_begin") is True, "nobody saw the load begin")
        want((said["date_on_screen"], said["player_in_game"]) == found["saved"],
             f"the game shows {said['date_on_screen']} {said['player_in_game']}, the save is {found['saved']}")
        status = run.call("hoi4_status")
        want(status["screen"] == "map", f"the screen is {status['screen']}")
        return {k: said.get(k) for k in ("date_on_screen", "player_in_game", "seconds")}

    def log():
        said = run.call("hoi4_logs", tail=20)
        want(isinstance(said.get("lines"), list), "no lines of the error log came")
        return {"lines": len(said["lines"]), "last": said["lines"][-3:]}

    def picture():
        said = run.call("hoi4_screenshot")
        want(said.get("client_size"), "no picture came")
        if args.result:
            path = os.path.splitext(args.result)[0] + f"-{run.name}"
            for number, item in enumerate(c for c in said["_content"] if c.get("file")):
                shutil.copyfile(item["file"], f"{path}-{number}" + os.path.splitext(item["file"])[1])
        return {"size": said["client_size"]}

    def close():
        said = run.call("hoi4_shutdown", confirm=True)
        end = time.monotonic() + 30
        while alive(found["pid"]) and time.monotonic() < end:
            time.sleep(0.5)
        want(not alive(found["pid"]), "the game still runs")
        want(not os.path.exists(found["folder"]), "the private folder is still there")
        return {"by": said.get("by"), "seconds": said.get("seconds")}

    try:
        run.step("start hidden", start)
        run.step("no sound", sound, needed=False)
        if run.name == "own":
            run.step("the playset of the launcher", own_playset)
            return
        if run.name == "test" and args.tag:
            run.step("new game as the country of the start", direct_country)
        else:
            run.step("new game", new_game)
        run.step("read and press controls", controls, needed=False)
        if mode == "test":
            run.step("event from the console", event, needed=False)
        run.step("ten days", ten_days)
        run.step("save", save)
        run.step("load, proven by date and country", load)
        run.step("ten days after the load", ten_days)
        if args.panels:
            run.step("read a menu and the research panel from the picture", panels, needed=False)
        run.step("error log", log, needed=False)
        run.step("picture", picture, needed=False)
    finally:
        if found.get("pid"):
            run.step("close", close)


def alive(pid):
    handle = ctypes.windll.kernel32.OpenProcess(0x100000, False, pid)
    if not handle:
        return False
    running = ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x102
    ctypes.windll.kernel32.CloseHandle(handle)
    return running


def server_command(prefix):
    """The server of this installation, as the installer registers it with an agent."""
    path = os.path.join(prefix, "app", "hoi4-live-tools.cmd")
    if os.path.isfile(path):
        return [path]
    raise SystemExit(f"{prefix} is no installation of Live Tools. Install first: python install.py --prefix {prefix}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--prefix", default=os.path.join(os.environ.get("LOCALAPPDATA", ""), "hoi4-live-tools"),
                        help="the folder Live Tools is installed in")
    parser.add_argument("--mod", help="a mod folder for the run in test mode")
    parser.add_argument("--event", default="news.1", help="the event for the run in test mode")
    parser.add_argument("--country", help="a country of the start screen, by its name there")
    parser.add_argument("--bookmark", help="a start date of the start screen, by its text there")
    parser.add_argument("--tag", help="the run in test mode starts straight as this country, for example SWE")
    parser.add_argument("--own", action="store_true", help="a third run: a start without any argument")
    parser.add_argument("--panels", action="store_true", help="also read a menu and the research panel from the picture")
    parser.add_argument("--only", choices=("campaign", "test", "own"), help="one of the runs")
    parser.add_argument("--result", help="write the JSON here too")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("Hidden play needs Windows.")
    args.mod = os.path.abspath(args.mod) if args.mod else None
    command, steps, began = server_command(args.prefix), [], time.time()
    with tempfile.TemporaryDirectory(prefix="hidden check ") as pictures:
        for name, mode in (("campaign", "play"), ("test", "test"), ("own", "test")):
            if name != args.only and (args.only or name == "own" and not args.own):
                continue
            os.environ["HOI4_LIVE_MODE"] = mode
            with McpClient(command, image_dir=pictures) as client:
                desktop = Desktop(client.proc.pid)
                try:
                    client.initialize()
                    play(Run(name, client, desktop, steps), args, mode)
                except Failed:
                    pass
                finally:
                    desktop.close()
    status = subprocess.run([os.path.join(args.prefix, "hoi4-live.cmd"), "status"], stdout=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, creationflags=0x08000000).stdout.decode("utf-8", "replace")
    try:
        left = json.loads(status)["hidden_games"]
    except (ValueError, KeyError):
        left = status
    steps.append({"run": "after", "step": "hoi4-live status shows no hidden game", "passed": left == [], "result": left})
    report = {"passed": all(s["passed"] for s in steps), "failed": [f"{s['run']}: {s['step']}" for s in steps
                                                                    if not s["passed"]],
              "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(began)),
              "minutes": round((time.time() - began) / 60, 1), "steps": steps}
    text = json.dumps(report, indent=1, ensure_ascii=False)
    if args.result:
        with open(args.result, "w", encoding="utf-8") as stream:
            stream.write(text + "\n")
    print(text)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
