# Install

## What changes in 1.7.0

On Windows, macOS and Linux x86_64, 1.7.0 reads the current open beta **1.20.3.0.bb4c (9926)**.
Pausing and resuming work without the telemetry mod, START in the lobby is pressed again when ignored, tool replies are
smaller, and `hoi4-live modlog` turns the lines your mod writes into series and a report.
If the Windows reader refuses a different build, the clock and state tools use their other sources.
See the [changelog](../CHANGELOG.md) and [Game versions](GAME_VERSIONS.md).

The installer downloads both packages, checks their contents and starts the reader before replacing either
package. If a download is missing or damaged, your existing installation stays in place.

## Install 1.7.0

HOI4 Live Tools installs per user, without administrator rights, into one folder. The same installer runs on every
system; what it installs depends on the system (see [Status](STATUS.md)).

| | Install folder | What is installed |
| --- | --- | --- |
| macOS | `~/Library/Application Support/hoi4-live-tools` | native runtime (Apple silicon) with the in-game command module, the Python server, the `hoi4-live` command |
| Windows | `%LOCALAPPDATA%\hoi4-live-tools` | the Python server, the native reader and the [module of hidden play](HIDDEN_PLAY.md#what-it-puts-on-your-computer) on x86_64, the `hoi4-live` command |
| Linux x86_64 | `~/.local/share/hoi4-live-tools` | the native reader, the `hoi4-live` command |

Every system needs **Python 3.9 or newer** and an internet connection for the first install (the release from GitHub,
and on Windows and macOS the Python server's packages from PyPI: numpy, Pillow, OpenCV, and PyObjC on macOS).

The server starts in **play mode**, which refuses the console, effects, events and the other test tools. To test a mod,
[switch test mode on](MOD_TESTING.md#switch-test-mode-on) before the client starts the server; then
[Testing a mod or scenario](MOD_TESTING.md) is the place to start. Campaigns are in
[Play a campaign](CAMPAIGN_GUIDE.md).

### macOS

**You need:** a Mac with Apple silicon (M1 or later), Hearts of Iron IV **1.20.3.0.bb4c (9926)** from Steam, Python 3.9+
(python.org, or Apple's command-line tools: `xcode-select --install`), about 16 GB of memory, and a display that can
show a 1920x1080 window (an external monitor, or a "More Space" display setting on a large laptop screen).

**Install:**

```sh
curl -fsSL https://github.com/hoopsmc/HOI4-Live-Tools/releases/download/v1.7.0/install.sh | sh
```

Then, once:

1. **Memory access.** The native runtime reads the game's memory with the debugger right that macOS gives to signed
   developer tools. Turn on Developer mode and add your user to the `_developer` group, then log out and back in:

   ```sh
   sudo DevToolsSecurity -enable
   sudo dseditgroup -o edit -a "$USER" -t user _developer
   ```

   The release's runtime is already signed with the debugger entitlement; the installer verifies it.
2. **Input and screen.** The app that starts the tools (your terminal or MCP client) needs **Accessibility** and
   **Screen Recording** in System Settings > Privacy & Security. The doctor names the app.
3. **The game's display.** In the game's Options > Graphics: Windowed, 1920x1080, UI scaling 1.0.
4. Run `hoi4-live doctor` and fix what it lists.

If you downloaded an archive with a browser instead of the installer, remove the quarantine flag from the runtime:
`xattr -d com.apple.quarantine hoi4-live-native`.

### Windows

**You need:** Windows 10 or 11, Hearts of Iron IV **1.20.3.0.bb4c (9926)** from Steam, Python 3.9+, and
the Windows OCR component for English (installed with an English display language). FFmpeg is optional.

On Windows the game starts hidden: no window, no sound, and your mouse and keyboard stay free
([Hidden play](HIDDEN_PLAY.md)). That needs about 5 GB of free memory, 8 GB with mods, and a local NTFS drive. To watch
the game, ask your agent for a visible one. For a visible game use borderless, or a window smaller than the screen, and
UI scale 1.

**Install** (PowerShell):

```powershell
irm https://github.com/hoopsmc/HOI4-Live-Tools/releases/download/v1.7.0/install.ps1 | iex
```

The Python server starts in play mode. For mod testing, the main use on Windows, write this into
`%LOCALAPPDATA%\hoi4-live-tools\config.json` (create the file when it is missing; an update keeps it) and restart your
client:

```json
{"mode": "test"}
```

The other two ways, with the entries for Claude Code and Codex, are under
[Switch test mode on](MOD_TESTING.md#switch-test-mode-on). `HOI4_LIVE_MODE=campaign` starts a campaign session.

Then run `hoi4-live doctor`. On x86_64 the Python server automatically opens its matching native reader for the
running game. Ask your agent to launch the game, it needs no start from you. Your client runs as your ordinary Windows user. No administrator
rights are needed. Ask for `hoi4_time` with `{"action":"status"}` and check `source`. A native query that cannot
verify the game returns a reason. The ordinary state and clock tools can still use their other sources.
See [Windows usage and configuration](LEGACY_WINDOWS_USAGE.md).

### Linux

Use the native Linux x86_64 game from Steam, build **1.20.3.0.bb4c (9926)**. The reader needs glibc 2.35
or newer and a local X11 or Xwayland desktop with a private Xauthority file.

```sh
curl -fsSL https://github.com/hoopsmc/HOI4-Live-Tools/releases/download/v1.7.0/install.sh | sh
```

Restart your coding client and run `hoi4-live doctor`. Run [`hoi4-live start`](OWNED_LINUX_LAUNCHER.md)
in a terminal and leave it running. Load a game and ask your agent for the date with `hoi4_overview`.
Use `hoi4-live start --test` for script flags, variables and other countries' factory counts.
The reader only connects to a game it starts. You give the orders and answer events.

See [what the Linux reader returned in a running game](dev/PORTING_STATUS.md#linux-build-9926).

### Manual install from the release files

Open [release 1.7.0](https://github.com/hoopsmc/HOI4-Live-Tools/releases/tag/v1.7.0) and use `1.7.0` for `<version>`.

- `hoi4-live-tools-<version>.zip` (all three systems), unpack it and run `python3 install.py` (Windows: `python
  install.py`) in that folder. It also downloads the native archive for your system.
- `hoi4-live-native-<version>-macos-arm64.tar.gz`, `...-windows-x86_64.tar.gz` and `...-linux-x86_64.tar.gz`
  contain the native runtime (the macOS archive also holds `libhoi4live_inproc.dylib`, the in-game command module, and its `MODULE.md`).
- `SHA256SUMS.txt`: check a download with `shasum -a 256 -c SHA256SUMS.txt --ignore-missing` (Linux: `sha256sum -c`),
  and its build provenance with `gh attestation verify <file> --repo hoopsmc/HOI4-Live-Tools`. For a file of 1.5.1 use
  `--repo hoops-mccann-dev/HOI4-Live-Tools`: it was built under this earlier name of the account.

### MCP clients

The installer registers the servers with the clients whose configuration it finds: Claude Code (`~/.claude.json`),
Codex (`~/.codex/config.toml`), Cursor (`~/.cursor/mcp.json`) and OpenCode (`~/.config/opencode/opencode.json`). Each
file is backed up once (`<file>.hoi4live.bak`) and changed atomically. Choose clients with `--register
claude,codex` (or `none`), and run `hoi4-live register` again later. Restart the client after a registration.

| Server | System | Command | Serves |
| --- | --- | --- | --- |
| `hoi4-live-play` | macOS | `<install folder>/hoi4-live mcp` | the native runtime's tools for the campaign started with `hoi4-live play` |
| `hoi4-live` | Windows, macOS | `<install folder>/app/hoi4-live-tools` (Windows: `app\hoi4-live-tools.cmd`) | the Python server |
| `hoi4-live` | Linux | `<install folder>/native/hoi4-live-native --connect <install folder>/run/current` | 10 tools, including [eight game reads checked in play](dev/PORTING_STATUS.md#linux-build-9926) |

The following examples register the macOS campaign server by hand. For Claude Code, run

```sh
claude mcp add --scope user hoi4-live-play -- "$HOME/Library/Application Support/hoi4-live-tools/hoi4-live" mcp
```

For Codex, in `~/.codex/config.toml` (a long tool timeout matters: a wait for a game date can take minutes):

```toml
[mcp_servers.hoi4-live-play]
command = '/Users/YOU/Library/Application Support/hoi4-live-tools/hoi4-live'
args = ['mcp']
startup_timeout_sec = 30
tool_timeout_sec = 1800
```

Cursor (`~/.cursor/mcp.json`) takes `{"mcpServers": {"hoi4-live-play": {"command": "...", "args": ["mcp"]}}}`;
OpenCode takes `{"mcp": {"hoi4-live-play": {"type": "local", "command": ["...", "mcp"], "enabled": true}}}`.

### Update and uninstall

**From 1.5.2**, run the install command above again. The old updater can miss the Windows reader. If you already
used it, run the install command to repair the installation and restart the client.

**Upgrading from 1.5.1 with test mode enabled in a client?** Run the install command above again.
The 1.5.2 installer keeps the client's environment settings. The older `hoi4-live update` command
runs the 1.5.1 installer once and can clear those settings. Test mode in `config.json` is unaffected.

- `hoi4-live update` follows GitHub's Latest release and keeps your version if it is newer. Pass
  `--version X.Y.Z` to select a specific release.
- `hoi4-live uninstall` removes the program, the native runtime, the command and the client registrations it wrote;
  `--purge` also removes `config.json` and `artifacts/`.
- `hoi4-live status` prints the installed version, paths and registrations.

The installer never touches the game, its settings, your playset or your saves, and never changes a system security
setting. If your shell does not find `hoi4-live`, use the full path the installer printed (`<install
folder>/hoi4-live`), or add `~/.local/bin` to your `PATH`.

## From a checkout (contributors)

```sh
git clone https://github.com/hoopsmc/HOI4-Live-Tools.git
cd HOI4-Live-Tools
python3 install.py                     # installs this checkout, same layout as a release
```

A checkout install on macOS and Linux downloads the native runtime of the checkout's version from its release; for a
version that has no published release it ends with exit code 5 (the Python parts installed): pass `--native <archive>`
with a native archive you built, or `--native skip`.

Building the native runtime needs Rust (stable) and, on macOS, Xcode's command-line tools; the macOS runtime for a
given game build is generated from the sources as described in [Game versions](GAME_VERSIONS.md).
