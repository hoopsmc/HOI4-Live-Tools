"""The address tables in layouts/, one for each exact hoi4.exe. The module is compiled with the same files."""

import hashlib
import json
import re
from pathlib import Path

from ..errors import ToolError

FOLDER = Path(__file__).resolve().parent / "layouts"
ADDRESSES = frozenset("""
console_manager console_split console_execute pause_toggle gui idler game_state tag_table ingame_idler_type
menu_idler_type game_state_type application_type session_type single_server_type network_server_type
dedicated_server_type proxy_server_type
""".split())
OFFSETS = frozenset("""
place_slot idler_paused idler_application application_session session_server state_date state_speed state_player
tag_stride gui_controls gui_hover control_name control_type control_flags control_shown type_name window_children
text_box_text button_face face_text drag_owner window_outer
""".split())
VISIBLE_HINT = ("A visible start takes the screen, mouse and keyboard of the person at this computer. Ask them first, "
                "then call hoi4_launch with visible=true.")


class Layout:
    """Every address of one build as an attribute, for example `layout.idler`."""

    def __init__(self, data):
        for part, names in (("addresses", ADDRESSES), ("offsets", OFFSETS)):
            given = data.get(part) or {}
            if set(given) != names:
                raise ValueError(f"{part}: missing {sorted(names - set(given))}, unknown {sorted(set(given) - names)}")
            for name, value in given.items():
                if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-f]{1,8}", value):
                    raise ValueError(f"{name} must be a hexadecimal text, not {value!r}")
                setattr(self, name, int(value, 16))
        if not re.fullmatch(r"[0-9a-f]{64}", data.get("sha256", "")) or not data.get("game_version"):
            raise ValueError("sha256 and game_version are required")
        self.sha256, self.game_version = data["sha256"], data["game_version"]


def tables(folder=FOLDER):
    return [Layout(json.loads(path.read_text(encoding="utf-8"))) for path in sorted(Path(folder).glob("windows-*.json"))]


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def for_executable(path, found_version=None, folder=FOLDER):
    """The table of this exact file, or a refusal that names both versions. Nothing has started yet."""
    found, known = sha256(path), tables(folder)
    for table in known:
        if table.sha256 == found:
            return table
    raise ToolError(f"Hidden play does not know this game build. Installed: {found_version or 'unknown version'}. "
                    f"Supported: {', '.join(t.game_version for t in known)}. Nothing was started. {VISIBLE_HINT}",
                    {"error": "unsupported_build", "found_version": found_version, "found_sha256": found,
                     "supported": [t.game_version for t in known], "ask_person_first": True})
