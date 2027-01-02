# The module of hidden play

A small Windows library that lets Live Tools use a game nobody sees. The guide for players and mod makers is
[docs/HIDDEN_PLAY.md](../../docs/HIDDEN_PLAY.md). This page is for people who read or build the code.

## When it loads

The game looks for the controller library `xinput1_3.dll` beside its own program file. Live Tools starts a hidden game
from a private folder and puts the module there under that name. It never goes into the installed game. Without the
variables that Live Tools sets for its own start the module does nothing. For the hidden game it reports that no
controller is connected.

## What it does

- It gives the game a window focus, a pointer and keys of its own. The real ones are never read or moved.
- It closes the clipboard to the game.
- It answers one client on a named pipe: the server that started the game, recognised by its process number and a
  random token. The pipe belongs to the current user and takes no connection from another computer.
- It copies the finished picture when one is asked for, and sets how many pictures a second are drawn.
- It ends the game when the server is gone.

## The pipe

One line for each question, one for each answer: `<number> <command> <arguments>` and `<number> ok <text>` or
`<number> err <code> <text>`.

| Command | What it does |
|---|---|
| `hello <token>` | the first line of each connection |
| `info` | state of the session, size, pictures drawn |
| `news` | message boxes the game wanted to show |
| `ready` | take over the end of each picture |
| `pace <ms>` | the least time between two pictures |
| `picture` | write the next picture into the private folder |
| `hold <ms>`, `free` | keep the game still while the server reads |
| `place <control> ...` | where controls are. Only for controls in the game's own list |
| `point`, `button`, `wheel`, `key`, `type` | pointer and keys |
| `pause on`, `pause off` | the game's own pause |
| `run <hours>` | run the clock and stop at that hour |
| `console <line>` | the game's own console, only when the start allowed test mode |

There is no command that reads or writes an address the client names. Everything except the first group needs the main
menu or a campaign for one player. The module looks at the kind of the session's server each time and refuses a
multiplayer session, and also one it cannot tell.

## Addresses

They are data, one file for each exact `hoi4.exe`, in
[hoi4_live/hidden/layouts](../../hoi4_live/hidden/layouts). The build script compiles the same files into the module.
The module computes the SHA-256 of the program it runs in and refuses a file it does not know.

## Build and test

```
cargo build --manifest-path inproc/windows/Cargo.toml --release --locked
```

The feature `standin` builds a harmless program with the same kinds of objects in its memory. The tests in
`tests/test_hidden_play.py` and `tests/test_hidden_check.py` run everything against it, on a hidden desktop and without
the game:

```
cargo build --manifest-path inproc/windows/Cargo.toml --features standin
python tests/test_hidden_play.py
```
