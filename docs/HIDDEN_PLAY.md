# Hidden play on Windows

On Windows your agent uses a game you do not see. It has no window and no sound, and it leaves your mouse, your
keyboard, your clipboard and the program you are working in alone. You go on with your work while the agent tests your
mod or plays a campaign.

This is how Live Tools starts the game on Windows. You switch nothing on. When you want to watch, ask your agent for a
[visible game](#watch-the-game-instead).

## What you need

- Windows 10 or 11 and the [installed Live Tools](INSTALL.md#windows)
- Hearts of Iron IV **1.20.3.0.bb4c (9926)**. With another version the start is refused before anything runs, and the
  answer names both versions.
- Free memory: about 5 GB for the base game, 8 GB with mods. Very large mods take more.
- A local drive with NTFS for the private start folder. That is the ordinary format of Windows drives.
- Steam running, so that the game has your DLC

The game itself may lie in any of your Steam libraries, on any drive. If it lies somewhere else, set `game_dir` in
`config.json`.

## Start

Ask for what you want in your own words, for example:

> Test my mod in D:\mods\my_mod. Start as Sweden, fire my_mod.1, take the second option, run ten days and show me
> what is new in the error log.

Your agent then works like this:

| The agent calls | What happens |
|---|---|
| `hoi4_launch {"mods": ["D:/mods/my_mod"], "country": "SWE"}` | The game starts hidden with this one mod and goes straight into a new game as Sweden. |
| `hoi4_fire_event {"event": "my_mod.1"}` | The event opens. The answer has its title, text and options. |
| `hoi4_popups {"action": "answer", "option": 1}` | The second option is pressed. |
| `hoi4_time {"action": "step", "days": 10}` | The clock runs for ten days and stops at the hour. |
| `hoi4_logs {"since": "launch"}` | The new lines of `error.log`. |
| `hoi4_shutdown {"confirm": true}` | The game closes through its own menu. |

Firing events and using the console need [test mode](MOD_TESTING.md#switch-test-mode-on). Everything else in this
example works in play mode too.

### Choose the mods

| Argument of `hoi4_launch` | What the game loads |
|---|---|
| nothing | the playset you used last in the Paradox launcher |
| `mods` | these mod folders, in this order. `[]` is the base game. |
| `playset` | a playset of the launcher, by its name |
| `country` | goes straight into a new game as this tag, for example `"SWE"` |

### A long start

A large mod or a busy computer can need many minutes. `hoi4_launch` answers within a minute and says how far the start
is. Calling it again goes on waiting for the same start, and `hoi4_status` shows the progress. Live Tools keeps waiting
as long as the game moves. If the game ends, the next answer says why.

## What your agent can do

- **Start and end:** choose the mods and the country, or the scenario and a major country on the game's start screen
  (`hoi4_new_game`), save, load, go back to the main menu, close.
- **Read:** date, speed, pause, your country, open events with their text and options, and the values the
  [native reader](STATUS.md#platforms) knows. These come from the game's memory and need no picture.
- **Press:** every button and entry of the game's own windows, by the name it has in the interface files or by its
  text. `hoi4_ui_inspect` lists what is open. This works for the windows of your mod as well.
- **Run the clock:** pause, speed, and an exact number of days.
- **Test:** console commands, effects, events, trigger checks and the error log, in test mode.
- **Look:** `hoi4_screenshot` takes a picture of the game when a picture is what you want.

The [Windows tools](tools.md) are called the same way for a hidden and a visible game. Panels such as production, research
and the army are read from the picture of the game, which takes longer than a press by name. A tool that needs a
visible game says so in its answer.

## Your own game stays yours

You can play while your agent tests. A game you started is left alone: no input goes to it and it is never closed. If
there is not enough memory for a second game, the start is refused with that reason.

To let the agent work in the game you have open, tell it so. It then calls `hoi4_launch` with `attach=true` and uses
your mouse and keyboard.

## See it and stop it

A hidden game ends

- when the agent calls `hoi4_shutdown`
- when your coding client or its server closes, also after a crash
- after 60 minutes without a tool call
- when the computer runs out of memory

`hoi4-live status` lists the hidden games that run now. `hoi4-live stop` ends them. Saves are kept in
`%LOCALAPPDATA%\hoi4-live-hidden\saves` and can be loaded again by name.
Your own saves can be loaded too and are never changed. When a name exists in both places the newer save is used, and
the answer names its folder and time.

## Watch the game instead

Ask your agent for a visible game. It calls `hoi4_launch` with `visible=true`. That game takes your screen, mouse and
keyboard, so the agent asks you before it starts one. It never opens a visible game by itself, also when a hidden start
fails.

## Settings

All are optional. They go into `%LOCALAPPDATA%\hoi4-live-tools\config.json`, for example
`{"hidden": {"idle_minutes": 20}}`.

| Setting | Default | Meaning |
|---|---|---|
| `folder` | `auto` | where the private start folders and the saves lie |
| `size` | `[1920, 1080]` | size of the game's picture |
| `cores` | `auto` | processor cores the game may use. `auto` is half of them. |
| `memory_to_start_gb` | `auto` | free memory a start needs. `auto` is 5, with mods 8. |
| `memory_floor_gb` | `2` | the game is closed when less than this is free |
| `idle_minutes` | `60` | the game is closed after this time without a tool call. `0` turns it off. |
| `answer_seconds` | `50` | how long one `hoi4_launch` call waits before it says how far the start is |

## What it puts on your computer

For each start Live Tools makes a private folder in `%LOCALAPPDATA%\hoi4-live-hidden`. It holds links to the game's
data, a copy of its program file, and settings, logs and saves of its own. Nothing is written into the game folder or into your
Documents folder. The private folder is removed when the game ends, or at the next start after a crash.

One small file of Live Tools works inside the hidden game: `hoi4-live-hidden.dll`. It lies in
`%LOCALAPPDATA%\hoi4-live-tools\native`. Each private start folder gets a copy under the name `xinput1_3.dll`, the
controller library the game loads from its own folder. It gives the hidden game a pointer and keys of its own, answers
the server on a private connection, and copies the picture when one is asked for. It is never in your installed game,
so your controller and other libraries beside the game, such as the
[HOI4 Script Extender](https://github.com/hoopsmc/hoi4-script-extender), work as before.

## An antivirus program objects

A new library that works inside another program can look suspicious to an antivirus program. If the file is removed or
blocked, `hoi4_launch` says so and nothing starts.

You can check what the file is:

- Its source is public in this repository: [inproc/windows](../inproc/windows/README.md).
- GitHub builds it for each release from that source. `gh attestation verify <archive> --repo hoopsmc/HOI4-Live-Tools`
  proves it for the downloaded archive `hoi4-live-native-<version>-windows-x86_64.tar.gz`.
- The installer compares the archive with the published checksums and notes the checksum of the file in
  `install.json`. Live Tools compares it again before each start.

Keep your protection on. Report the file as a false detection to the maker of your antivirus program, or ask for a
visible game. `hoi4-live update` puts a removed file back.

## Remove it

`hoi4-live uninstall` ends a hidden game and removes Live Tools with the module. Add `--purge` to delete your settings and
the saves of hidden games too.
