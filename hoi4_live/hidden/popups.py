"""Event windows, news and notices of a hidden game, read from the game's own controls."""

from ..perception.popups import Button, Popup

NEWS = "EventWindow_News"
OPTION = "event_option_entry"


def _inner(window, name):
    return next((n for n in window.below() if n.called(name) and n.visible()), None)


def events(game):
    """Open event windows in the shape the other popup tools use. Every button keeps its control."""
    if not any(name.startswith("EventWindow") for name in game.controls.names(everything=True)):
        return []
    game.controls.read()
    found = []
    for node in game.controls.visible():
        if not node.kind.endswith("Window") or not any(s.startswith("EventWindow") for s in (node.name, node.type)):
            continue
        labels = []
        for row in node.below():
            if row.called(OPTION) and row.visible():
                label = _inner(row, "Name")
                if label:
                    labels.append(label)
        if not labels:
            continue
        where = game.controls.places([node, *labels])
        x, y = where.get(node.address, (0, 0))
        buttons = []
        for label in labels:
            at = where.get(label.address)
            if at:
                button = Button([at[0], at[1], 200, 24], label.text)
                button.control = label
                buttons.append(button)
        buttons.sort(key=lambda b: b.box[1])
        popup = Popup("news" if node.called(NEWS) else "event", [x, y, 600, 500], buttons, None, 1.0)
        title, text = _inner(node, "Title"), _inner(node, "Description")
        popup.title, popup.text = title.text if title else None, text.text if text else None
        popup.window = node.address
        found.append(popup)
    return found


def press(game, button):
    game.controls.press_node(button.control)


def decide(game, accept=True):
    """Answer a confirmation window. Returns what it said, or None when none is open."""
    game.controls.read()
    want = "accept_button" if accept else "decline_button"
    for node in game.controls.visible():
        if node.called(want) and node.parent:
            title, text = _inner(node.parent, "title"), _inner(node.parent, "description")
            game.controls.press_node(node)
            game.frames(5)
            return {"title": title.text if title else None, "text": text.text if text else "",
                    "answered": "ok" if accept else "cancel"}
    return None


def notices(game, most=4):
    """Close windows that only inform: an OK button and nothing to decide. Returns their titles."""
    titles = []
    for _ in range(most):
        game.controls.read()
        for node in game.controls.visible():
            if not node.called("ok_button") or not node.parent:
                continue
            window = node.parent
            if any(n.label in ("decline_button", "accept_button", "save_button") and n.visible() for n in window.below()):
                continue
            title = _inner(window, "title") or _inner(window, "Title")
            game.controls.press_node(node)
            game.frames(5)
            titles.append(title.text if title else window.label)
            break
        else:
            break
    return titles
