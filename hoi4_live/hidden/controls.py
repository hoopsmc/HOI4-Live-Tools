"""The game's own controls: what is open, what it says, where it is, press it.

The game keeps one list of every control that exists. Each has a name from the interface files, the texts it shows
and, for a window, its children. Everything is read while the game stands still, so a window that builds itself anew
is never read half. A press counts only when the game itself says that its pointer is on the wanted control.
"""

import re
import struct
import time

from .host import HiddenError

LABEL = "CInstantTextBox"
# Places inside a control where the pointer is tried, from its upper left corner.
PROBES = ((14, 12), (30, 16), (60, 20), (8, 6), (4, 4), (100, 30), (3, 14), (20, 3), (150, 60), (40, 50))


def plain(text):
    """A text of the game without its colour codes and icons."""
    text = re.sub(r"\x13[^\x13]*\x13|£\S+\s?", "", text)
    return re.sub("[§\x11].", "", text).strip()


class Control:
    __slots__ = ("address", "kind", "name", "type", "shown", "parent", "children", "text")

    def __init__(self, address):
        self.address, self.parent, self.children, self.text = address, None, [], ""

    @property
    def label(self):
        return self.name or self.type or "?"

    def line(self):
        """This control and the windows around it, innermost first."""
        control = self
        while control:
            yield control
            control = control.parent

    def path(self):
        return "/".join(reversed([control.label for control in self.line()]))

    def visible(self):
        return all(control.shown for control in self.line())

    def called(self, name):
        return name in (self.name, self.type)

    def inside(self, name):
        return any(control.called(name) for control in self.line())

    def below(self):
        """Every control inside this one."""
        for child in self.children:
            yield child
            yield from child.below()

    def button(self):
        return "Button" in self.kind or "CheckBox" in self.kind


class Controls:
    def __init__(self, game):
        self.game, self.layout = game, game.layout
        self.nodes, self._types, self._kinds = {}, {}, {}

    # ------------------------------------------------------------------ read
    def _list(self):
        manager = self.game.process.pointer(self.game.at("gui"))
        return self.game.process.pointers(manager + self.layout.gui_controls)

    def _kind(self, table):
        """The class name of an object, from the type information in front of its function table."""
        if table not in self._kinds:
            memory, base, name = self.game.process, self.game.base, "?"
            try:
                if base < table < base + (1 << 27):
                    locator = memory.pointer(table - 8)
                    raw = memory.read(base + memory.integer(locator + 12) + 16, 120)
                    name = re.sub(r"^\.\?A[VU]|@@$", "", raw.split(b"\0")[0].decode("latin1"))
            except HiddenError:
                pass
            self._kinds[table] = name
        return self._kinds[table]

    def _type(self, address):
        if address and address not in self._types:
            try:
                self._types[address] = self.game.process.text(address + self.layout.type_name, 200)
            except HiddenError:
                self._types[address] = ""
        return self._types.get(address, "")

    def _name(self, address, raw):
        at = self.layout.control_name
        size, room = struct.unpack_from("<QQ", raw, at + 16)
        if room == 15 and size < 16:
            return raw[at:at + size].decode("utf-8", "replace")
        try:
            return self.game.process.text(address + at, 200)
        except HiddenError:
            return ""

    def _look(self, address):
        layout, memory = self.layout, self.game.process
        raw = memory.read(address, layout.control_flags + 1)
        node = Control(address)
        node.kind = self._kind(struct.unpack_from("<Q", raw)[0])
        node.name = self._name(address, raw)
        node.type = self._type(struct.unpack_from("<Q", raw, layout.control_type)[0])
        node.shown = bool(raw[layout.control_flags] & layout.control_shown)
        node.text = self._words(node)
        self.nodes[address] = node
        return node

    def _words(self, node):
        layout, memory = self.layout, self.game.process
        try:
            if node.kind == LABEL:
                return plain(memory.text(node.address + layout.text_box_text))
            if node.kind.endswith("ButtonStandard"):
                face = memory.pointer(node.address + layout.button_face)
                if self._kind(memory.pointer(face)) == "CTextSprite":
                    return plain(memory.text(face + layout.face_text))
        except HiddenError:
            pass
        return ""

    def read(self):
        """All controls of this moment."""
        self.nodes = {}
        with self.game.held():
            for address in self._list():
                if address not in self.nodes:
                    self._look(address)
            for node in list(self.nodes.values()):
                if not node.kind.endswith("Window"):
                    continue
                try:
                    children = self.game.process.pointers(node.address + self.layout.window_children, 20000)
                except HiddenError:
                    continue
                for address in children:
                    child = self.nodes.get(address) or self._look(address)
                    child.parent = node
                    node.children.append(child)
        return self

    def names(self, everything=False):
        """Names of shown controls, without stopping the game. Both ends of the list are enough for a loading
        screen, which is always among the newest or the oldest."""
        memory, layout, found = self.game.process, self.layout, set()
        listed = self._list()
        for address in listed if everything else listed[:40] + listed[-200:]:
            try:
                raw = memory.read(address, layout.control_flags + 1)
                if raw[layout.control_flags] & layout.control_shown:
                    kind = self._type(struct.unpack_from("<Q", raw, layout.control_type)[0])
                    found.add(kind or self._name(address, raw))
            except HiddenError:
                pass
        return found

    # ------------------------------------------------------------------ find
    def visible(self, inside=None):
        return [n for n in self.nodes.values() if n.visible() and (not inside or n.inside(inside))]

    def find(self, wanted, inside=None, fresh=True, pattern=False):
        """Visible controls with this name, else with this text, else with it somewhere in their text. With
        `pattern` the text is a regular expression."""
        if fresh:
            self.read()
        seen = self.visible(inside)
        named = [n for n in seen if n.called(wanted)]
        if named:
            return named
        if pattern:
            try:
                rule = re.compile(wanted, re.I)
            except re.error as exc:
                raise HiddenError(f"{wanted!r} is no regular expression: {exc}", "bad_argument")
            return ([n for n in seen if n.text and rule.fullmatch(n.text)]
                    or [n for n in seen if n.text and rule.search(n.text)])
        low = wanted.casefold()
        return [n for n in seen if n.text.casefold() == low] or [n for n in seen if low in n.text.casefold()]

    def shows(self, *names):
        """The first of these names that is on the screen."""
        self.read()
        return next((name for name in names if any(n.called(name) for n in self.visible())), None)

    def places(self, nodes):
        """Where controls are now: {address: (x, y)}. One that is gone is left out."""
        found = {}
        for start in range(0, len(nodes), 500):
            part = nodes[start:start + 500]
            said = self.game.ask("place " + " ".join(hex(n.address) for n in part))
            for node, text in zip(part, said.split(";")):
                if text != "-":
                    found[node.address] = tuple(map(int, text.split(",")))
        return found

    def place(self, node):
        """The place of one control. The game stands still and the control must still be the one that was read: a
        menu that builds itself anew destroys controls, and asking a destroyed one would end the game."""
        with self.game.held():
            memory = self.game.process
            if node.address not in self._list() or self._kind(memory.pointer(node.address)) != node.kind:
                raise HiddenError(f'"{node.label}" is gone, its window was built anew', "control_gone")
            found = self.places([node])
        if node.address not in found:
            raise HiddenError(f'"{node.label}" is gone', "control_gone")
        return found[node.address]

    def listing(self, inside=None, pattern=None, limit=200):
        """What is on the screen, for an agent: names, texts and places."""
        self.read()
        rows = [n for n in self.visible(inside) if n.text or n.button()]
        if pattern:
            rule = re.compile(pattern, re.I)
            rows = [n for n in rows if rule.search(n.text) or rule.search(n.path())]
        where = self.places(rows) if rows else {}
        width, height = self.game.size
        out = []
        for node in rows:
            x, y = where.get(node.address, (-1, -1))
            if 0 <= x < width and 0 <= y < height:
                out.append({"name": node.label, "path": node.path(), "text": node.text, "button": node.button(),
                            "x": x, "y": y})
        return out[:limit], len(out)

    # ------------------------------------------------------------------ press
    def _under(self):
        manager = self.game.process.pointer(self.game.at("gui"))
        return self.game.process.pointer(manager + self.layout.gui_hover)

    def under_pointer(self):
        """The path of the control the game itself sees under its pointer, or None for the map."""
        try:
            address = self._under()
            self.read()
        except HiddenError:
            return None
        node = self.nodes.get(address) or self._owner(address)
        return node.path() if node else None

    def _owner(self, address):
        """The window whose background lies under the pointer."""
        memory = self.game.process
        try:
            if self._kind(memory.pointer(address)) != "CButtonDrag":
                return None
            window = memory.pointer(address + self.layout.drag_owner)
        except HiddenError:
            return None
        return self.nodes.get(window) or self.nodes.get(window + self.layout.window_outer)

    def _targets(self, node):
        """What may lie under the pointer for a press on this control. A label is pressed by the button beside it."""
        targets = {node.address}
        if node.kind == LABEL and node.parent:
            targets |= {n.address for n in node.parent.children if n.button()}
        return targets

    def aim(self, node):
        """Put the pointer on the control and prove it. Returns the point."""
        self._into_view(node)
        targets = self._targets(node)
        x, y = self.place(node)
        width, height = self.game.size
        over = set()
        for dx, dy in PROBES:
            at = x + dx, y + dy
            if not (0 <= at[0] < width and 0 <= at[1] < height):
                continue
            self.game.point(*at)
            self.game.frames(3)
            under = self._under()
            if under in targets or (node.kind == LABEL and node.parent and self._owner(under) is node.parent):
                return at
            if under in self.nodes:
                over.add(self.nodes[under].path())
        raise HiddenError(f'"{node.text or node.label}" cannot be reached with the pointer. There lies: '
                          f"{', '.join(sorted(over)) or 'nothing'}.", "control_covered", covered_by=sorted(over))

    def _into_view(self, node):
        """Scroll a list until the control lies in its visible part. One turn is measured, the rest follows."""
        width, height = self.game.size
        if height < 300 or not (node.inside("games") or any("grid" in n.label.lower() or "list" in n.label.lower()
                                                            for n in node.line())):
            low, high = 0, height
        else:
            low, high = 130, height - 70
        step = 0
        for _ in range(12):
            x, y = self.place(node)
            if low <= y <= high or not 0 <= x < width:
                return
            turns = -1 if y > low else 1
            if step:
                turns = max(-60, min(60, round((height // 2 - y) / step))) or turns
            over = max(40, min(x + 10, width - 40)), height // 2
            self.game.wheel(*over, turns)
            settled = None
            for _ in range(20):
                time.sleep(0.15)
                now = self.place(node)[1]
                if now == settled:
                    break
                settled = now
            if settled == y:
                return
            step = abs((settled - y) / turns)
        raise HiddenError(f'"{node.text or node.label}" did not come into view', "control_covered")

    def press_node(self, node, button="left", clicks=1):
        at = self.aim(node)
        for _ in range(clicks):
            self.game.click(*at, button)
        return {"name": node.label, "path": node.path(), "text": node.text, "x": at[0], "y": at[1]}

    def press(self, wanted, inside=None, seconds=10, button="left", clicks=1, pattern=False):
        """Press a control by name or text. Waits for a window that is still opening."""
        end = time.monotonic() + seconds
        while True:
            last = HiddenError(f'"{wanted}" is not on the screen', "control_missing")
            try:
                for node in self.find(wanted, inside, pattern=pattern)[:12]:
                    try:
                        return self.press_node(node, button, clicks)
                    except HiddenError as exc:
                        if exc.code not in ("control_covered", "control_gone"):
                            raise
                        last = exc
            except HiddenError as exc:
                if exc.code != "torn_read":
                    raise
                last = exc
            if time.monotonic() > end:
                raise last
            time.sleep(0.4)

    def try_press(self, wanted, inside=None):
        """Press a control when it is there and can be reached. False when it cannot."""
        try:
            self.press(wanted, inside, seconds=0)
            return True
        except HiddenError as exc:
            if exc.code in ("control_missing", "control_covered", "control_gone", "torn_read"):
                return False
            raise

    def wait(self, *names, seconds=15):
        """Until one of these names is on the screen. Returns it."""
        end = time.monotonic() + seconds
        while True:
            start = time.monotonic()
            try:
                found = self.shows(*names)
            except HiddenError as exc:
                if exc.code != "torn_read":
                    raise
                found = None
            if found:
                return found
            if time.monotonic() > end:
                raise HiddenError(f"{' or '.join(names)} did not appear within {seconds} seconds", "control_missing",
                                  on_screen=sorted({n.text for n in self.visible() if n.text})[:25])
            # A look stops the game for a moment, so it gets most of the time for itself.
            time.sleep(min(4, max(0.4, 4 * (time.monotonic() - start))))
