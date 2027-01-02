"""The MCP server with the stand-in program in the place of the game, for test_hidden_check."""

import functools
import sys

import helpers  # noqa: F401
import test_hidden_play as standin

from hoi4_live.hidden import backend, game

if __name__ == "__main__":
    backend.HiddenGame = functools.partial(game.HiddenGame, module=standin.MODULE, layout=standin.standin_layout(),
                                           program=standin.PROGRAM)
    from hoi4_live import __main__ as server
    sys.exit(server.main([]))
