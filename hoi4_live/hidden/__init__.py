"""Hidden play on Windows: the game on a desktop that nobody sees, steered from inside.

    layout      the addresses of each supported hoi4.exe, kept as data in layouts/
    folder      the private start folder and profile, and the clean-up after a crash
    windows_api the Windows functions this package calls
    host        the hidden desktop, the process and its job, the pipe to the module, the memory of the game
    game        start, clock, console, new game, save, load, close
    controls    the game's own controls: list, find, press, scroll
    popups      event windows and notices, read from the controls
    picture     a picture of the game as an array
    backend     window, capture, input and clipboard for the platform layer, and the switch of a session

The person at the computer keeps mouse, keyboard, focus and clipboard. Nothing here falls back to them.
"""


class Hidden:
    """What marks a hidden game. Its real class is game.HiddenGame."""


def of(session):
    """The hidden game this session plays, or None."""
    game = getattr(session, "hidden", None)
    return game if isinstance(game, Hidden) else None


def own_cfg(session):
    """The settings with the person's own game folder, also while a hidden game with a private folder runs."""
    return session._before_hidden["cfg"] if of(session) else session.cfg
