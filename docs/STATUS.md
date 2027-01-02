# Status

This page covers [HOI4 Live Tools 1.7.0](INSTALL.md) and the game records behind its platform support.

## Platforms

1.7.0 for Windows, macOS and Linux x86_64 reads the current open beta
1.20.3.0.bb4c (9926). The native reader refuses every other build with a message
([Game versions](GAME_VERSIONS.md)). On Windows, the clock and state tools then use their other sources.

| | macOS (Apple silicon) | Windows | [Linux x86_64](INSTALL.md#linux) |
| --- | --- | --- | --- |
| Runtime | Native runtime | Python server with native reads and screen controls | Native reader |
| Start of the game | you start it, or `hoi4_launch` | [hidden](HIDDEN_PLAY.md), or visible when you ask for it | `hoi4-live start` |
| Tools | over 200 ([reference](TOOL_REFERENCE.md)) | [Windows tools](tools.md) | 10 tools, [eight game reads checked in play](dev/PORTING_STATUS.md#linux-build-9926) |
| Native game build | 1.20.3.0.bb4c (9926) | 1.20.3.0.bb4c (9926) | 1.20.3.0.bb4c (9926) |
| Registered with MCP clients | yes: `hoi4-live-play` (native) and `hoi4-live` (Python) | yes: `hoi4-live` | yes, `hoi4-live` |
| `hoi4-live play` (a campaign from a plan) | yes | hands the campaign to the Python server | no |
| Mod testing ([test mode](MOD_TESTING.md#switch-test-mode-on)) | console, effects, events, trigger checks, screenshots, logs and native reads | launcher playset, console, events, trigger and focus checks, localisation sweep, `error.log`, saves and native reads | script flags, variables and factory counts across countries |
| In-game command module | experimental ([details](IN_GAME_MODULE.md)) | no | no |

On [Linux x86_64](INSTALL.md#linux), the installer registers `hoi4-live` with the MCP clients it detects.
[Start the game with Live Tools](OWNED_LINUX_LAUNCHER.md) to read the clock and player, economy,
divisions, research, factories, open events and completed focuses. Test mode adds the eighth read,
script flags and variables, and lets you compare factory counts across countries.
The [9926 game check](dev/PORTING_STATUS.md#linux-build-9926) covered all eight reads.
No research project or focus was in progress during that check. The Linux reader cannot list the
focus catalogue, give orders, answer events or run a campaign with `hoi4-live play`.

The Windows reader checks the game build, then reads the clock, player, national factory counts,
political power, stability, war support, division IDs and locations, research slot counts, completed technology IDs, open events and the factory
levels of owned states. Test mode lets you compare countries and check script flags and variables.
Windows commander data is unavailable. Research time remaining, the full
focus list, balance of power, convoy detail and division experience are outside the verified contract.

## macOS

Reads, orders, saving and reloading were checked in the running game on 9926: the clock, research, national
focus, construction, equipment production, training, agency creation, armies, movement and battle plans, air,
fleets and decisions. Saving stops when the game loses input focus, so keep the game window in front while it saves.

### Limits on macOS

These limits affect the named windows or fields on 9926. Other ways to give the same order stay available.

- `occupation` omits extra resistance and the state it comes from. State totals stay visible.
  `occupation_law` cannot use the occupied territories panel.
- `politics_options` and `politics_choose` cannot use the advisor button.
- `diplomacy` and `diplomacy_act` cannot read action dialogs or scroll the state list. `diplomacy_state` works.
- `events` lists events, but `event_choose` cannot find the option buttons.
- `doctrine_adopt` cannot use the chooser. `doctrines` lists doctrines.
- `design_*` and `production_*` cannot read draft variants or the equipment picker. Adding production lines works.
- `fleet_create`, `fleet_split` and `navy_ui` cannot check typed names.
- `air_wing_*` cannot read the wing popup. Splitting wings works through the in-game module.
- `train` and `deploy_locations` cannot read template rows in the recruitment panel. Queuing training works
  through the in-game module.
- `special_projects_panel`, `special_project_assign` and `special_project_recruit` cannot use the project and
  scientist pickers. `special_projects` shows facilities and scientists.
- `state_slots` cannot read slot templates.
- `construction_*` cannot use Find, place buildings on the map or clear the selection by clicking. `army_move`
  works without Find.

On a Retina display the Python server reads the map and its date in a 1920x1080 window. If the standard title bar
is the only part the game exposes to Accessibility, the server checks its controls against the resolution the game
wrote in the current `system.log`. Without verified bounds it sends no input and reads no screen. For a process
check without a screen read, use `hoi4_status` with `look=false`.

## Windows

The native reader is new in 1.6.0. The desktop server learns shortcuts for built-in controls with your
playset and keyboard profile. The Windows test confirmed a temporary key for speed 5 and the F2 and F1
map controls. For a mod button, click its label. State IDs go through Find.
See [test shortcuts](MOD_TESTING.md#test-shortcuts).

## Known gaps

- Army headquarters (a DLC feature) are not supported.
- A testing session on macOS is started by hand (attach, then the runtime as the MCP server, see
  [Testing a mod](MOD_TESTING.md)).
- On macOS, mod checks run through `hoi4_test` (test plans, file and localisation sweeps,
  [Testing a mod](MOD_TESTING.md)). `hoi4_check_focus` and the namespace smoke test exist only in the Windows
  Python server.
- No full 1936-1945 campaign has been finished.

The [changelog](../CHANGELOG.md) lists every change.
