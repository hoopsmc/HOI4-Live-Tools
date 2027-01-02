"""The private start folder of one hidden game.

    <root>/run-<number>/run.json   who runs here: server, game, playset
    <root>/run-<number>/game       copies of the small program files, links to the data folders of the installation
    <root>/run-<number>/profile    settings, playset, logs, saves of this game
    <root>/run-<number>/local      what the game and a Script Extender keep under LOCALAPPDATA
    <root>/saves                   saves of ended hidden games

Nothing is written into the installation or into the person's own game folder. Links are removed as links: their
contents are never visited.
"""

import json
import os
import re
import shutil
import stat
import time
import uuid
from pathlib import Path

from ..errors import ToolError
from ..platform.windows_shortcuts import _DATA, _FILES, _SETTINGS

MODULE = "xinput1_3.dll"
EXTENDER = "winmm.dll"
SHADERS = ("bgfx_shader.sh", "bgfx_compute.sh")
DLC_RECORDS = ("launcher-v2.sqlite", "dlc_signature")
RECORD = "run.json"


def root(cfg):
    """Where hidden games live: the `folder` setting, else the local data folder of this user."""
    from .. import platform
    chosen = (cfg.data.get("hidden") or {}).get("folder") or "auto"
    return Path(platform.current().local_data_dir()) / "hoi4-live-hidden" if chosen == "auto" else Path(chosen)


def is_link(path):
    return getattr(os.lstat(path), "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


def link(path, target):
    import _winapi
    _winapi.CreateJunction(str(target), str(path))


def write(path, text):
    """UTF-8 with the line ends of the game's own files."""
    path.write_bytes(text.encode("utf-8"))


def write_json(path, data):
    fresh = path.with_suffix(".new")
    write(fresh, json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    os.replace(fresh, path)


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _field(text, name):
    found = re.search(r'(?m)^\s*' + name + r'\s*=\s*"([^"]*)"', text)
    return found.group(1) if found else None


class RunFolder:
    def __init__(self, base, number=None):
        self.base = Path(base)
        self.path = self.base / ("run-" + (number or uuid.uuid4().hex[:12]))
        self.game, self.profile, self.local = (self.path / name for name in ("game", "profile", "local"))
        self.saves = self.profile / "save games"
        self.kept = []

    @property
    def record(self):
        return read_json(self.path / RECORD) or {}

    def note(self, **values):
        write_json(self.path / RECORD, dict(self.record, **values))

    # ------------------------------------------------------------------ build
    def build(self, game_dir, user_dir, module, mods=None, size=(1920, 1080), server=None,
              program="hoi4.exe"):
        """Lay out the folder. `mods`: a list of mod folders, or None for the playset of the person."""
        from . import windows_api
        self.path.mkdir(parents=True)
        system, here = windows_api.file_system(self.path)
        if system.upper() not in ("NTFS", "REFS") or not here:
            raise ToolError(f"Hidden play needs a folder on a local NTFS drive for its links. {self.base} is on "
                            f"{system or 'an unknown file system'}. Set hidden.folder in config.json to another folder.",
                            {"error": "hidden_folder_unsupported", "folder": str(self.base), "file_system": system})
        self.note(server=server, started=time.time(), game=None)
        for folder in (self.game, self.profile / "mod", self.saves, self.local):
            folder.mkdir(parents=True)
        self._copy_installation(Path(game_dir), Path(module), program)
        enabled = self._playset(Path(user_dir)) if mods is None else [self._mod(Path(mod)) for mod in mods]
        chosen = read_json(Path(user_dir) / "dlc_load.json") or {}
        write_json(self.profile / "dlc_load.json",
                   {"enabled_mods": enabled, "disabled_dlcs": chosen.get("disabled_dlcs") or []})
        self._settings(Path(user_dir), size)
        for name in DLC_RECORDS:
            if (Path(user_dir) / name).is_file():
                shutil.copyfile(Path(user_dir) / name, self.profile / name)
        self.note(mods=[self._mod_name(entry) for entry in enabled])
        return enabled

    def _copy_installation(self, source, module, program):
        settings = read_json(source / _SETTINGS)
        if not isinstance(settings, dict) or not isinstance(settings.get("gameDataPath"), str):
            raise ToolError(f"{source / _SETTINGS} cannot be read. Let Steam verify the game files.",
                            {"error": "game_files_damaged"})
        settings["gameDataPath"] = self.profile.as_posix()
        for path in source.iterdir():
            name = path.name.casefold()
            if name in _DATA and path.is_dir():
                link(self.game / path.name, path.resolve())
            elif (name in _FILES or name in SHADERS or name in (EXTENDER, program)) and path.is_file():
                shutil.copyfile(path, self.game / path.name)
        write(self.game / _SETTINGS, json.dumps(settings, indent=1, ensure_ascii=False))
        shutil.copyfile(module, self.game / MODULE)

    def _add(self, name, text, target):
        """One mod: its descriptor with the real folder, and the folder under the name the profile tools expect."""
        text = re.sub(r"(?m)^\s*(path|archive)\s*=.*$", "", text).strip()
        where = target.as_posix().replace('"', "")
        entry = "mod/" + name + ".mod"
        key = "archive" if target.is_file() else "path"
        write(self.profile / entry, f'{text}\n{key}="{where}"\n')
        if target.is_dir() and not (self.profile / "mod" / name).exists():
            link(self.profile / "mod" / name, target.resolve())
        return entry

    def _mod(self, folder):
        try:
            text = (folder / "descriptor.mod").read_text(encoding="utf-8-sig")
        except OSError:
            raise ToolError(f"{folder} is no mod folder: it has no readable descriptor.mod.", {"field": "mods"})
        name = re.sub(r"[^A-Za-z0-9_-]", "_", folder.name) or "mod"
        while (self.profile / "mod" / (name + ".mod")).exists():
            name += "_"
        return self._add(name, text, folder.resolve())

    def _playset(self, user_dir):
        """The mods the person has switched on, from dlc_load.json. A missing one is named, never left out quietly."""
        listed = (read_json(user_dir / "dlc_load.json") or {}).get("enabled_mods") or []
        enabled = []
        for entry in listed:
            try:
                text = (user_dir / entry).read_text(encoding="utf-8-sig", errors="replace")
                where = _field(text, "path") or _field(text, "archive")
                target = user_dir / where
                if not where or not target.exists():
                    raise OSError("its folder is missing")
            except (OSError, TypeError) as exc:
                raise ToolError(f"The playset names {entry}, which cannot be used ({exc}). Correct the playset in the "
                                "Paradox launcher or pass mods.", {"error": "playset_broken", "entry": entry})
            enabled.append(self._add(Path(entry).stem, text, target))
        return enabled

    def _mod_name(self, entry):
        text = (self.profile / entry).read_text(encoding="utf-8")
        return _field(text, "name") or Path(entry).stem

    def _settings(self, user_dir, size):
        """A plain window of the chosen size, without sound. Only the language comes from the person's settings."""
        try:
            language = _field((user_dir / "settings.txt").read_text(encoding="utf-8-sig", errors="replace"), "language")
        except OSError:
            language = None
        if not re.fullmatch(r"l_[a-z_]+", language or ""):
            language = "l_english"
        write(
            self.profile / "settings.txt",
            f'language="{language}"\n'
            f"graphics={{\n gui_scale=1.000000\n size={{ x={size[0]} y={size[1]} }}\n fullScreen=no\n borderless=no\n"
            " refreshRate=60\n}\n"
            "music_volume=0.000000\nmaster_volume=0.000000\n"
            'autosave="NEVER"\nsave_as_binary=no\nawards_message_seen=yes\n')

    # ------------------------------------------------------------------ remove
    def keep_saves(self):
        """Move the saves of this game to the shared folder of hidden saves."""
        kept = []
        for save in self.saves.glob("*.hoi4") if self.saves.is_dir() else ():
            target = self.base / "saves" / save.name
            target.parent.mkdir(exist_ok=True)
            os.replace(save, target)
            kept.append(str(target))
        return kept

    def remove(self, keep_logs_in=None):
        """Take the folder away. Returns the kept saves. Links go first, as links."""
        if not self.path.is_dir():
            return self.kept
        self.kept += self.keep_saves()
        for name in ("logs", "crashes"):
            source = self.profile / name
            if keep_logs_in and source.is_dir():
                shutil.copytree(source, Path(keep_logs_in) / name, dirs_exist_ok=True)
        for folder in (self.game, self.profile / "mod"):
            for path in folder.iterdir() if folder.is_dir() else ():
                if is_link(path):
                    os.rmdir(path)
        self._delete(self.path)
        return self.kept

    def _delete(self, folder):
        """Delete what is left. A link that should not be there any more stops it."""
        for path in folder.iterdir():
            if is_link(path) or path.is_symlink():
                raise OSError(f"{path} is a link")
            if path.is_dir():
                self._delete(path)
            else:
                try:
                    path.unlink()
                except PermissionError:
                    os.chmod(path, stat.S_IWRITE)
                    path.unlink()
        folder.rmdir()


def runs(base):
    base = Path(base)
    return [RunFolder(base, path.name[4:]) for path in sorted(base.glob("run-*")) if path.is_dir()] if base.is_dir() else []


def find_save(cfg, name):
    """A save for a hidden game: kept from an earlier one, else from the person's own folder. Read only."""
    for folder in (root(cfg) / "saves", Path(cfg.saves_dir)):
        if (folder / (name + ".hoi4")).is_file():
            return folder / (name + ".hoi4")
    return None


def playset_mods(user_dir, name):
    """The mod folders of a playset of the Paradox launcher, in load order."""
    import sqlite3
    source = Path(user_dir) / "launcher-v2.sqlite"
    if not source.is_file():
        raise ToolError("The Paradox launcher has no playsets here yet.", {"field": "playset"})
    database = sqlite3.connect(source.as_uri() + "?immutable=1", uri=True)
    try:
        sets = {row[1]: row[0] for row in database.execute("select id, name from playsets where not isRemoved")}
        match = [n for n in sets if n.casefold() == name.casefold()]
        if not match:
            raise ToolError(f"The launcher has no playset named {name}. It has: {', '.join(sorted(sets)) or 'none'}.",
                            {"field": "playset", "playsets": sorted(sets)})
        rows = database.execute("select m.displayName, m.dirPath from playsets_mods p join mods m on m.id = p.modId "
                                "where p.playsetId = ? and p.enabled order by p.position", (sets[match[0]],)).fetchall()
    except sqlite3.Error as exc:
        raise ToolError(f"The playsets of the Paradox launcher cannot be read: {exc}", {"field": "playset"})
    finally:
        database.close()
    missing = [title for title, folder in rows if not folder or not Path(folder).is_dir()]
    if missing:
        raise ToolError(f"These mods of the playset are not on this computer: {', '.join(map(str, missing))}",
                        {"field": "playset", "missing": missing})
    return [folder for _, folder in rows]
