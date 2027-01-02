"""The hidden desktop, the game's process, the pipe to the module inside it, and reading its memory."""

import ctypes as C
import hashlib
import json
import os
import secrets
import struct
import subprocess
import threading
import time
from pathlib import Path

from ..errors import ToolError
from . import windows_api as win

MODULE_FILE = "hoi4-live-hidden.dll"
ENDED = "the hidden game has ended"


class HiddenError(ToolError):
    """Something a hidden game could not do. It never leads to real input or a visible window."""

    def __init__(self, message, code="hidden_failed", **details):
        super().__init__(message, dict(details, error=code))

    @property
    def memory(self):
        """Memory the game has asked for, in megabytes."""
        found = win.PROCESSMEMORY(length=C.sizeof(win.PROCESSMEMORY))
        win.GetProcessMemoryInfo(self.handle, C.byref(found), found.length)
        return found.committed >> 20

    def code(self):
        return self.details["error"]


class Process:
    """One program on its own desktop. It ends with this server: the job closes when the server does."""

    def __init__(self, exe, arguments, env, folder, cores=None):
        name = f"hoi4-live-{os.getpid()}-{secrets.token_hex(4)}"
        self.desktop = win.CreateDesktop(name, None, None, 0, win.DESKTOP_ALL, None)
        self.handle = self.job = None
        self.exit_code = None
        if not self.desktop:
            raise HiddenError(f"Windows gave no hidden desktop (error {win.last_error()}).", "no_hidden_desktop")
        try:
            self._start(exe, arguments, env, folder, cores, win.window_station() + "\\" + name)
        except BaseException:
            self.close()
            raise

    def _start(self, exe, arguments, env, folder, cores, desktop):
        self.job = win.CreateJobObject(None, None)
        limits = win.EXTENDED_LIMITS()
        limits.basic.flags = win.KILL_ON_JOB_CLOSE
        if cores and cores < (os.cpu_count() or 1):
            limits.basic.flags |= 0x10
            limits.basic.affinity = (1 << cores) - 1
        if not win.SetInformationJobObject(self.job, 9, C.byref(limits), C.sizeof(limits)):
            raise HiddenError(f"Windows gave no job for the game (error {win.last_error()}).", "no_job")
        block = "".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda item: item[0].upper())) + "\0"
        startup = win.STARTUPINFO(cb=C.sizeof(win.STARTUPINFO), desktop=desktop)
        made = win.PROCESS_INFORMATION()
        line = C.create_unicode_buffer(subprocess.list2cmdline([str(exe), *arguments]))
        flags = win.CREATE_SUSPENDED | win.CREATE_UNICODE_ENVIRONMENT | win.BELOW_NORMAL_PRIORITY
        if not win.CreateProcess(str(exe), line, None, None, False, flags, C.create_unicode_buffer(block, len(block)),
                                 str(folder), C.byref(startup), C.byref(made)):
            raise HiddenError(f"Windows did not start the game (error {win.last_error()}).", "start_failed")
        self.handle, self.pid = made.process, made.pid
        # Still suspended: no child of the game can slip out of the job.
        inside = win.AssignProcessToJobObject(self.job, self.handle)
        if inside:
            win.ResumeThread(made.thread)
        win.CloseHandle(made.thread)
        if not inside:
            win.TerminateProcess(self.handle, 1)
            raise HiddenError(f"The game could not join its job (error {win.last_error()}).", "no_job")

    def alive(self):
        return bool(self.handle) and win.WaitForSingleObject(self.handle, 0) == win.STILL_RUNNING

    def wait(self, seconds):
        return not self.handle or win.WaitForSingleObject(self.handle, int(seconds * 1000)) != win.STILL_RUNNING

    def code(self):
        code = win.W.DWORD()
        if self.handle and win.GetExitCodeProcess(self.handle, C.byref(code)):
            self.exit_code = code.value
        return self.exit_code

    def close(self):
        """End the game and everything it started, then let go of it."""
        if self.job:
            win.TerminateJobObject(self.job, 0)
        if self.handle:
            self.wait(15)
            self.code()
        for handle in (self.handle, self.job):
            if handle:
                win.CloseHandle(handle)
        if self.desktop:
            win.CloseDesktop(self.desktop)
        self.handle = self.job = self.desktop = None

    # ------------------------------------------------------------------ memory, read only
    def read(self, address, size):
        buffer, got = C.create_string_buffer(size), win.SIZE()
        if (not self.handle or address < 0x10000 or not 0 < size <= 1 << 24
                or not win.ReadProcessMemory(self.handle, address, buffer, size, C.byref(got)) or got.value != size):
            raise HiddenError("the memory of the game could not be read", "torn_read" if self.alive() else "game_ended")
        return buffer.raw

    def pointer(self, address):
        return struct.unpack("<Q", self.read(address, 8))[0]

    def integer(self, address):
        return struct.unpack("<i", self.read(address, 4))[0]

    def byte(self, address):
        return self.read(address, 1)[0]

    def text(self, address, limit=20000):
        """A text object of the game. Up to 15 bytes lie inside the object, longer ones behind a pointer."""
        raw = self.read(address, 32)
        size, room = struct.unpack_from("<QQ", raw, 16)
        if size > limit or room < size or room > 1 << 24:
            raise HiddenError("there is no text at this place", "torn_read")
        if not size:
            return ""
        data = raw[:size] if room < 16 else self.read(struct.unpack_from("<Q", raw)[0], size)
        return data.decode("utf-8", "replace")

    def pointers(self, address, limit=200000):
        """A list of the game: where it is, its room, its length."""
        data, room, count = struct.unpack("<Qii", self.read(address, 16))
        if not 0 <= count <= min(limit, room):
            raise HiddenError("there is no list at this place", "torn_read")
        return struct.unpack(f"<{count}Q", self.read(data, count * 8)) if count else ()


class Pipe:
    """Questions to the module. Each has a time limit. A late answer costs its connection, never the session."""

    def __init__(self, name, token, process, module=None):
        self.module = module
        self.path, self.token, self.process = "\\\\.\\pipe\\" + name, token, process
        self._lock = threading.Lock()
        self._stream, self._number = None, 0
        self.greeting = None

    def _open(self, seconds):
        """The module opens its pipe once it has checked the game's file. A file that is gone is told at once."""
        end = time.monotonic() + seconds
        while True:
            try:
                self._stream = open(self.path, "r+b", buffering=0)
                break
            except OSError as exc:
                if not self.process.alive():
                    raise HiddenError(ENDED, "game_ended")
                if time.monotonic() > end or (self.module and not os.path.exists(self.module)):
                    raise HiddenError(
                        "The module of hidden play did not answer. An antivirus program may have removed or blocked it. "
                        "See docs/HIDDEN_PLAY.md, \"An antivirus program objects\".", "module_silent") from exc
                time.sleep(0.1)
        self.greeting = dict(part.split("=", 1) for part in self._round("hello " + self.token).split() if "=" in part)

    def _round(self, line):
        self._number += 1
        self._stream.write(f"{self._number} {line}\n".encode("utf-8"))
        got = b""
        while not got.endswith(b"\n"):
            part = self._stream.read(65536)
            if not part:
                raise OSError("the pipe was closed")
            got += part
        number, _, rest = got.decode("utf-8", "replace").rstrip("\n").partition(" ")
        state, _, said = rest.partition(" ")
        if number != str(self._number):
            raise OSError("an answer to another question")
        said = said.replace("\\\\", "\0").replace("\\n", "\n").replace("\0", "\\")
        if state != "ok":
            code, _, text = said.partition(" ")
            raise HiddenError(f"{line.split()[0]}: {text or code}", code or "hidden_failed")
        return said

    def connect(self, seconds):
        with self._lock:
            self._open(seconds)
            return self.greeting

    def ask(self, line, seconds=130):
        if "\n" in line or "\r" in line:
            raise HiddenError("a command is one line", "bad_argument")
        with self._lock:
            if self._stream is None:
                self._open(10)
            box = {}

            def work(stream=self._stream):
                try:
                    box["said"] = self._round(line)
                except Exception as exc:
                    box["failed"] = exc

            helper = threading.Thread(target=work, daemon=True, name="hidden pipe")
            helper.start()
            helper.join(seconds)
            if "said" in box:
                return box["said"]
            failed = box.get("failed")
            if isinstance(failed, HiddenError):
                raise failed
            self._drop(close=not helper.is_alive())
            self.process.wait(2)
            if not self.process.alive():
                raise HiddenError(f"{ENDED} during \"{line.split()[0]}\"", "game_ended")
            if helper.is_alive():
                raise HiddenError(f"The hidden game did not answer \"{line.split()[0]}\" in {seconds} seconds. It still "
                                  "runs, other tools may work.", "no_answer")
            raise HiddenError(f"The connection to the hidden game broke: {failed}", "pipe_broken")

    def _drop(self, close=True):
        # Closing a handle that another thread still reads from would wait for that read.
        stream, self._stream = self._stream, None
        if stream and close:
            try:
                stream.close()
            except OSError:
                pass

    def close(self):
        self._drop()


def module_path(prefix=None):
    """The module the installer put beside the native reader, unchanged since then, or why it cannot be used."""
    prefix = Path(prefix or Path(__file__).resolve().parents[3])
    path = prefix / "native" / MODULE_FILE
    why = (" An antivirus program may have removed or changed it. docs/HIDDEN_PLAY.md says what this file is and how to "
           "check it.")
    try:
        wanted = json.loads((prefix / "install.json").read_text(encoding="utf-8"))["native"]["hidden_module"]["sha256"]
    except (OSError, KeyError, TypeError, ValueError):
        raise HiddenError("The module of hidden play is not installed. Run hoi4-live update.", "module_missing")
    try:
        found = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        raise HiddenError(f"The module of hidden play is missing ({path}).{why} hoi4-live update puts it back.",
                          "module_missing")
    if found != wanted:
        raise HiddenError(f"The module of hidden play was changed after the installation ({path}).{why}",
                          "module_changed")
    return path
