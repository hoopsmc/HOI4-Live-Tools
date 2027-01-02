"""A picture of a hidden game. The module writes the raw rows, this turns them into red, green and blue."""

import numpy as np

from .host import HiddenError

TEN_BIT = 24
BLUE_FIRST = (87, 88, 90, 91, 93)


def convert(raw, width, height, form):
    """Raw rows of four bytes for each point as an array of height x width x 3."""
    if len(raw) != width * height * 4:
        raise HiddenError("the picture of the game is incomplete", "no_picture")
    if form == TEN_BIT:
        points = np.frombuffer(raw, "<u4").reshape(height, width)
        return np.stack([(points >> shift & 255).astype(np.uint8) for shift in (2, 12, 22)], 2)
    points = np.frombuffer(raw, np.uint8).reshape(height, width, 4)
    return np.ascontiguousarray(points[..., 2::-1] if form in BLUE_FIRST else points[..., :3])


def take(game):
    width, height, form = map(int, game.ask("picture", 30).split())
    path = game.folder.path / "picture.raw"
    raw = path.read_bytes()
    path.unlink()
    return convert(raw, width, height, form)
