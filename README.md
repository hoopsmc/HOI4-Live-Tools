<h1 align="center">HOI4 Live Tools</h1>

<p align="center">
  An <a href="https://modelcontextprotocol.io/">MCP</a> server that lets your coding agent test your <em>Hearts of Iron IV</em> mods and play the game live.
</p>

<p align="center">
  <a href="https://hoi4factory.app"><img src="https://hoi4factory.app/img/workshop/cards/website.gif" width="100%" alt="HOI4 Factory website"></a>
  <a href="https://docs.hoi4factory.app/hoi4-live-tools/"><img src="https://hoi4factory.app/img/workshop/cards/docs.gif" width="100%" alt="Documentation"></a>
  <a href="https://discord.gg/rAXesGcT2t"><img src="https://hoi4factory.app/img/workshop/cards/discord.gif" width="100%" alt="HOI4 Factory Discord"></a>
  <a href="https://www.youtube.com/@ChaosRedux"><img src="https://hoi4factory.app/img/workshop/cards/youtube.gif" width="100%" alt="Chaos Redux on YouTube"></a>
</p>

<p align="center">
  <a href="https://github.com/hoopsmc/HOI4-Live-Tools/releases"><img alt="Download" src="https://img.shields.io/github/v/release/hoopsmc/HOI4-Live-Tools?include_prereleases&label=Download&logo=github&color=2ea44f"></a>
  <a href="https://ko-fi.com/hoopsmccann"><img alt="Ko-fi" src="https://img.shields.io/badge/Ko--fi-Support%20the%20Project-ff5e5b?logo=kofi&logoColor=white"></a>
  <a href="https://github.com/hoopsmc/HOI4-Live-Tools/issues"><img alt="Issues" src="https://img.shields.io/badge/Bugs%20%26%20Ideas-Issues-24292f?logo=github&logoColor=white"></a>
</p>

[![Front lines and army orders in a Hearts of Iron IV campaign](https://hoi4factory.app/img/workshop/live.gif)](https://hoi4factory.app/blog/hoi4-live-tools/loop-orders.mp4)

The campaign clip shows an order to take Poland on macOS. [Live Tools wiki](https://hoi4factory.app/wiki/tools/live-tools)

Use Claude Code, Codex, Cursor, OpenCode or another MCP client to launch the game, load a save, test an event and check the error log. On Windows the game runs hidden, so you keep your screen, mouse and keyboard ([how it works](docs/HIDDEN_PLAY.md)). Campaign play uses a separate set of rules for player actions.

> [!TIP]
> On Windows and macOS, select **HOI4 Live Tools** in [desktop Setup](https://hoi4factory.app/downloads). On Linux x86_64, [install the native reader separately](docs/INSTALL.md#linux). It can inspect game state while you play.

## Test my mod

Live Tools lets the agent check a mod’s recent changes against what happens in the running game.

| | What the agent does |
| --- | --- |
| **Finds what changed** | Reads your mod and its recent changes (events, focuses, decisions, ideas, interface windows, localisation, scripted effects and triggers) and turns them into claims to check. |
| **Checks the files first** | Missing localisation in every language the mod ships, undefined sprites, missing textures, unknown event ids, flags read but never set. |
| **Gets into the game** | Launches the game with your mod, on Windows without a window, or attaches to the game you started, then starts or loads a game as the right country. |
| **Exercises the content** | Fires your events and answers every option, takes focuses and decisions, checks triggers and `available` blocks, opens your interface windows and sets up situations with effects and the console. |
| **Plays through time** | Runs the game forward to the dates that matter while it watches `error.log`, `game.log` and the screen. |
| **Reports with evidence** | A report your modding agent can act on without seeing the game: verdict per claim, each finding with file and line or panel and element, the log line, a screenshot, the game date and the steps to reproduce. |

You can be as specific as you like ("Test the new Irish civil war events", "Check that `my_mod.12` fires on
1 March 1936 and every option works"), but you never have to be. A tester never edits your mod: it reports, and
your modding agent fixes.

> [!NOTE]
> The server starts in **play mode**, which refuses the console, effects, events and the other test tools. To test a mod,
> [switch test mode on](docs/MOD_TESTING.md#switch-test-mode-on) once: then every tool is open and no campaign rule
> applies. On macOS, start the game with your mods first; the agent attaches to it.
> [Testing a mod](docs/MOD_TESTING.md) has the details, test plans and the report format.

## What it can do

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Test mods</h3>
      Derives a test plan from what changed, or follows one your modding agent sends. Console, effects, events,
      trigger and focus checks, screenshots, <code>error.log</code> and <code>game.log</code>, run as one test plan
      by <code>hoi4_test</code>, with a structured report. On Windows it also launches the game hidden with your playset,
      sweeps the screen for missing localisation and fires a whole event namespace.
    </td>
    <td width="50%" valign="top">
      <h3>Read the game live</h3>
      The clock, economy, research, focus, production, construction, armies, fronts, battles, fleets, air wings,
      diplomacy, intelligence, supply, weather and the interface itself, read while the game keeps running. Reads
      never pause the game or move the cursor.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>Act like a player</h3>
      Over 100 typed action tools use ordinary player input: research and focuses, factories and railways,
      production lines and designs, laws, advisers, decisions and diplomacy, templates, armies, fronts and battle
      plans, encirclements, naval invasions, air missions, peace conferences. Each action is checked against the
      game afterwards and returns a receipt.
    </td>
    <td valign="top">
      <h3>Play whole campaigns</h3>
      <code>hoi4-live play</code> runs a country from a plan: an executor carries out the routine every game day,
      and the agent takes the decisions no rule covers. Plans ship for Italy, Ethiopia, Germany, China and Poland;
      for any other country the agent writes its own.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>Learn any mod</h3>
      Lists what a mod adds against the plain game (resources, buildings, decisions, focus trees, scripted
      interfaces and their buttons), inspects the mod's own panels, tries a button, sees what changed and saves
      what worked as a skill it can run again in later sessions and campaign plans.
    </td>
    <td valign="top">
      <h3>Campaign analytics</h3>
      Every campaign records its metrics and events: factories, divisions, equipment, losses, decisions and outcomes.
      The agent and you query them as time series and event logs while the game runs, in the export format of
      <a href="https://github.com/zVSciy/Hoi4_IC_Graphs">IC Graphs</a>.
    </td>
  </tr>
</table>

The native runtime's tools by family; every tool, with its arguments, is in the [tool reference](docs/TOOL_REFERENCE.md):

| Family | Covers |
| --- | --- |
| Testing | sessions, console, effects, events, trigger checks, screenshots, logs, test plans and reports |
| Session, time and plans | game speed, waiting for a date or an event, the standing plan and its executor, saves, alerts |
| Economy, construction and production | factories, resources, trade, the construction queue, railways, production lines, military industrial organisations |
| Research, focus and special projects | research slots, national focus, doctrines, special projects |
| Politics, diplomacy and intelligence | laws, advisers, decisions, diplomacy, factions, war goals, peace conferences, the intelligence agency |
| Army | divisions, armies and commanders, templates, training, fronts, battle plans, encirclements, orders |
| Navy and air | fleets, naval missions and invasions, convoys, air wings, air missions and bases |
| Map, supply, designs and equipment | states and provinces, supply, weather, war statistics, the tank, ship and plane designers, stockpiles |
| Mod panels and skills | inspecting and acting on any panel, saving and running learned skills |

## Install

### With HOI4 Agentic Setup (recommended)

1. On Windows or macOS, download **[HOI4 Agentic Setup](https://github.com/hoopsmc/HOI4-Mod-Setup/releases/latest)** and create a
   mod or import an existing one.
2. Tick **HOI4 Live Tools** among the optional workflows. The app installs it, registers it with your coding
   clients and shows **ready** on the project page.
3. Restart your coding client, open your mod and say **"Test my mod."**

### From the command line

You need Python 3.9 or newer and an MCP client. 1.7.0 for Windows, macOS and Linux x86_64 reads the current open beta **1.20.3.0.bb4c (9926)**.
The native reader refuses every other build with a message. On Windows, the clock and state tools then use their other sources.
On Linux, [start the game with Live Tools](docs/OWNED_LINUX_LAUNCHER.md). Your agent can read the game while you play.
Use `hoi4-live start --test` to check script flags, variables and factory counts across countries.

macOS and [Linux x86_64](docs/INSTALL.md#linux) (Linux requires glibc 2.35 or newer):

```sh
curl -fsSL https://github.com/hoopsmc/HOI4-Live-Tools/releases/download/v1.7.0/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://github.com/hoopsmc/HOI4-Live-Tools/releases/download/v1.7.0/install.ps1 | iex
```

The installer checks every file against the release checksums, installs for your user and registers the servers
with the MCP clients it finds (Claude Code, Codex, Cursor, OpenCode). Restart your client, then run:

```sh
hoi4-live doctor
```

It checks the install, the game and its version, memory access, the input and screen permissions, the game's
display settings, Steam and your mods, and prints the one step that fixes each missing item. It only reads and never
changes a system setting.

> [!IMPORTANT]
> On macOS, the first run needs memory access: Developer mode and your user in the `_developer` group. The doctor
> prints both commands for you to run. In the game, choose Options > Graphics: Windowed, 1920x1080, UI scaling 1.0.

<details>
<summary><b>Manual install, updates and uninstalling</b></summary>

<br>

Download [hoi4-live-tools-1.7.0.zip](https://github.com/hoopsmc/HOI4-Live-Tools/releases/download/v1.7.0/hoi4-live-tools-1.7.0.zip),
unpack it and run `python3 install.py`
(Windows: `python install.py`) in that folder. The installer downloads the matching native runtime on supported systems.

To register the server by hand, the macOS entry for Claude Code is:

```sh
claude mcp add hoi4-live-play -- "$HOME/Library/Application Support/hoi4-live-tools/hoi4-live" mcp
```

Other clients take the same command and argument.

**Upgrading from 1.5.1?** Run the install command above again. The old updater can remove
`HOI4_TEST_MODE` from your Claude Code or Codex configuration.

**Upgrading from 1.5.2?** Run the install command above again. After that, use `hoi4-live update`.
`hoi4-live uninstall` removes the program, the native runtime, the command and the client registrations.

Every system and client, step by step: [Install](docs/INSTALL.md). Windows usage and configuration:
[Windows: the Python server](docs/LEGACY_WINDOWS_USAGE.md).

</details>

### Platforms

| | macOS (Apple silicon) | Windows | [Linux x86_64](docs/INSTALL.md#linux) |
| --- | --- | --- | --- |
| Runtime | Native runtime, over 200 tools | Python server with native reads and screen controls | Native reader |
| The game you see | on your screen | [hidden](docs/HIDDEN_PLAY.md), or on your screen when you ask for it | on your screen |
| Mod testing | yes | yes, including your launcher playset | flags, variables and factory counts with `hoi4-live start --test` |
| Campaigns (`hoi4-live play`) | yes | through the Python server | no |
| Game version | 1.20.3.0.bb4c (9926) | 1.20.3.0.bb4c (9926) | 1.20.3.0.bb4c (9926) |
| New in 1.7.0 | clock without the telemetry mod, smaller replies, reports from your mod's log | the same, and START in the lobby is pressed again when it is ignored | no new reads |

On **Windows**, the game [starts hidden](docs/HIDDEN_PLAY.md): no window, no sound, and your own game stays yours.
Ask your agent for a visible game when you want to watch. The server reads the date and factory counts directly from the running game.
It checks which keys work for built-in controls with the active playset and keyboard profile.
The agent can click a mod button by its visible label and locate a state by name or ID through the game's Find window.
In [test mode](docs/MOD_TESTING.md#switch-test-mode-on), it can inspect a new country's factories,
read the text and choices of an open event and check which script flags an answer sets.
See [shortcuts in test mode](docs/MOD_TESTING.md#test-shortcuts) for a speed key and a mod button example.

> [!NOTE]
> The native runtime reads the open beta 1.20.3.0.bb4c (9926) and refuses any other build with a message, so it
> never reads wrong data. On Windows, the clock and state tools then use their other sources. [Game versions](docs/GAME_VERSIONS.md) shows how to check your build.
> [Status](docs/STATUS.md) lists what works on each system.

## Usage examples

**Event testing.** In a German campaign starting on 1 January 1936, the agent can fire `my_mod.1`,
run 60 days, select the first option in each pop-up and report Germany’s state and every new line in `error.log`.

**Campaign play.** On macOS, the agent can manage Italy’s campaign in Ethiopia against a deadline of 1937.

## Play a campaign

Start a new game as the country (Normal difficulty, historical AI), leave it paused on the first day and run:

```sh
hoi4-live play ITA "conquer Ethiopia before 1937"
```

The command attaches to your game, switches on the plan's executor, starts a supervisor and prints the connection instructions for the agent. The executor handles routine actions while the agent decides
the rest, from research and production to fronts, encirclements and peace deals. `hoi4-live report` shows where the
run stands; `hoi4-live stop` ends it. A long campaign continues in segments from the game's own saves.
[Play a campaign](docs/CAMPAIGN_GUIDE.md) walks through it, and [Plans and the executor](docs/PLAYING.md) explains how
the agent plays.

> [!IMPORTANT]
> Campaigns are played fair. **FAIR** (the default) follows common house rules; **META** allows the
> tricks a human player can use through the interface. Neither uses console commands, save editing, reload-to-undo
> or hidden enemy information. A test tool used during a campaign marks the run, which then no longer counts as a
> clean FAIR or META run.

On macOS an optional in-game command module posts the same commands a player's click posts, through the game's own
checks, which is faster and more precise than moving the mouse. It never edits the
game's files or saves, and is off unless you start the game with it: [The in-game command module](docs/IN_GAME_MODULE.md).

## HOI4 Factory tools

| Tool | What it does | How to get it |
| --- | --- | --- |
| [HOI4 Agentic Setup](https://github.com/hoopsmc/HOI4-Mod-Setup) | Prepares a new or existing mod for AI agents, installs the tools and keeps them updated. | [Desktop app](https://hoi4factory.app/downloads) or [browser ZIP export](https://hoi4factory.app/setup/) |
| [Agentic HOI4 Modding](https://github.com/hoopsmc/Agentic-HOI4-Modding) | Teaches a coding agent to plan, build and test a whole mod, with skills, specialist agents, an offline wiki and checks. | [Desktop](https://hoi4factory.app/downloads) or [browser Setup](https://hoi4factory.app/setup/) |
| [HOI4 Agent Tools](https://github.com/hoopsmc/hoi4-agent-tools) | Looks up script, finds errors, edits and draws maps, focus trees, technologies, windows and events, and tests mechanics. | [Desktop Setup](https://hoi4factory.app/downloads) |
| [HOI4 Imagegen](https://github.com/hoopsmc/hoi4-imagegen-mcp) | Makes all the art of a mod: icons, portraits, flags, event pictures, unit counters, buildings, interface skins and animated sprites. | [Desktop Setup](https://hoi4factory.app/downloads) |
| [HOI4 ComfyUI Portrait Workflow](https://github.com/hoopsmc/comfyui-hoi4-portraits) | Makes painted leader portraits from photos or descriptions, restores old photos and exports single pictures or whole folders. | [Desktop Setup](https://hoi4factory.app/downloads) with ComfyUI or RunPod |
| [HOI4 Blender Tools](https://github.com/hoopsmc/hoi4-blender-tools) | Opens, edits, checks, previews and exports the game’s 3D models and animations. | [Desktop Setup](https://hoi4factory.app/downloads)’s 3D workflow or separate add-on |
| [HOI4 Live Tools](https://github.com/hoopsmc/HOI4-Live-Tools) | Lets an agent use the running game: test a mod, read the campaign, give orders like a player and play whole campaigns. | [Desktop Setup](https://hoi4factory.app/downloads) on Windows and macOS. Separate Linux reader |
| [HOI4 Script Extender](https://github.com/hoopsmc/hoi4-script-extender) | Gives mods abilities the game’s own script does not have: new moments to react to, map changes, light and weather, camera scenes, windows and rules. | [Downloads and supported platforms](https://github.com/hoopsmc/hoi4-script-extender/releases/latest) |
| [HOI4 Engine Accelerator](https://github.com/hoopsmc/hoi4-engine-accelerator) | Explores a faster game simulation for test campaigns with the same outcome. | Experimental, no release yet |
| [ChaosX Bot](https://github.com/hoopsmc/chaosx-discord-bot) | Answers questions about Chaos Redux and Factory tools in Discord. | Separate Discord bot |

The kit’s `hoi4-live-playtest` skill calls Live Tools to check your changes in the running game. See the [integration guide](docs/integration.md) for registration and configuration.

## Documentation

| Page | For |
| --- | --- |
| [Install](docs/INSTALL.md) and [Troubleshooting](docs/TROUBLESHOOTING.md) | installing on every system, MCP clients, common problems |
| [Hidden play on Windows](docs/HIDDEN_PLAY.md) | the game your agent uses while you go on with your work |
| [Testing a mod or scenario](docs/MOD_TESTING.md) | the testing workflow, test plans and the report |
| [Numbers from your mod's log](docs/MODLOG.md) | `hoi4-live modlog`: series, milestones and a report from the lines your mod logs |
| [Playing a mod the tools have never seen](docs/LEARNING.md) | reading what a mod adds, learning its panels, saving skills |
| [Play a campaign](docs/CAMPAIGN_GUIDE.md) and [Plans and the executor](docs/PLAYING.md) | `hoi4-live play` from the first command to the report |
| [Campaign playbook](skills/hoi4-campaign-playbook/SKILL.md) | the strategy and the FAIR and META rules the agent plays by |
| [Tool reference](docs/TOOL_REFERENCE.md) and [Windows tools](docs/tools.md) | every tool with its arguments |
| [Status](docs/STATUS.md) and [Game versions](docs/GAME_VERSIONS.md) | what works where, and what happens when the game updates |
| [Integration](docs/integration.md) | the installer contract used by [HOI4 Agentic Setup](https://github.com/hoopsmc/HOI4-Mod-Setup) and [Agentic HOI4 Modding](https://github.com/hoopsmc/Agentic-HOI4-Modding) |
| [Every page](docs/README.md) and the [changelog](CHANGELOG.md) | the full index |
| [docs.hoi4factory.app](https://docs.hoi4factory.app) | docs for all [HOI4 Factory](https://hoi4factory.app) tools |

## Fair play and safety

- **Your own game, on your own computer.** The tools drive the game running on your machine.
- **Your files.** Nothing changes your game files, settings or mods. A campaign writes its own run folder and the
  game's own saves.
- **Your system.** Nothing changes a system security setting or asks for a password; the doctor prints the commands
  for you to run.
- **Not affiliated.** This is an independent fan project, not affiliated with or endorsed by Paradox Interactive.
  "Hearts of Iron IV" is a trademark of Paradox Interactive AB.

## Community and contributing

Bugs, questions and ideas: [GitHub Issues](https://github.com/hoopsmc/HOI4-Live-Tools/issues) or the
[Discord](https://discord.gg/rAXesGcT2t). A useful report names your system, the game version, the output of
`hoi4-live doctor`, the tool call and its reply. Support the project on [Ko-fi](https://ko-fi.com/hoopsmccann).

Pull requests are welcome. Python 3.9+: `python -m pip install -e .` and `python -m unittest discover -s tests`.
Rust (the native runtime): `cargo test --manifest-path native/Cargo.toml --locked`. The conventions are in
[AGENTS.md](AGENTS.md).

## Licence

HOI4 Live Tools is free for non-commercial use under the [PolyForm Noncommercial License 1.0.0](LICENSE): you may
use it, change it and share it for any non-commercial purpose. Commercial use, including selling it or a version of
it, running a paid service on it, or monetised videos and streams made with it, needs the author's permission.
Third-party notices are in [NOTICE](NOTICE).
