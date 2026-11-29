# GTA VI Rich Presence

A small Windows app that shows on your Discord profile that you are playing
**GTA VI** through the **VIctory** compatibility layer — with the game build,
the engine and launcher versions, your total playtime, the GTA VI icon and two
buttons.

```
┌──────────────────────────────────────────────────────────────┐
│ [GTA VI]  Playing GTA VI · Build 1.0.2.1                     │
│           Engine VIctory · Launcher AconteseNvidia 0.2.4.0   │
│           12h 34m playtime                                   │
│           a few seconds ago                                  │
│ [ Engine — VIctory ]  [ Launcher — AconteseNvidia ]          │
└──────────────────────────────────────────────────────────────┘
```

## Features

- **Zero configuration** — finds the game, the engine and the launcher by
  themselves.
- **Real versions** — build from your game folder, launcher version from its
  executable.
- **Playtime** — accumulated locally across sessions.
- **Cleans up** — the presence disappears when you stop playing.
- **Single instance** — safe to launch twice, only one copy runs.
- **Optional autostart** — starts with Windows.
- **No dependencies** — standard library only; the installer needs no Python.

## Install

1. Download `GTA6-RPC-Setup-<version>.exe` from the
   [Releases](../../releases) page.
2. Run it. If Windows SmartScreen appears, click **More info → Run anyway**
   (the build is not code-signed).
3. Keep **Start with Windows** checked if you want it to run automatically.
4. Finish. The app starts in the background and waits for the game.

Then launch GTA VI normally through **AconteseNvidia** or **ScarlettPort**.
The card appears within a few seconds and disappears when you close the game.

To uninstall, use *Settings → Apps → GTA VI Rich Presence → Uninstall*. Your
playtime file is left in `%LOCALAPPDATA%\GTA6RPC` and can be deleted manually.

The app runs in the background without a window or tray icon. To stop it
temporarily, end `gta6-rpc.exe` in Task Manager; it starts again on the next
logon if the autostart option is enabled.

> **Requires the Discord desktop app.** The browser version does not expose
> Rich Presence. Make sure *Settings → Activity Privacy → Show current activity
> as a status* is enabled.

## How it works

1. Every 5 seconds the app lists the running processes and looks for the
   game/engine executable (`victory.exe`, `game_scarlett_master.exe`, ...).
2. It derives the game build from the versioned game folder or from the
   launcher's `*.toml` (`game_dir = '...\GTA6.Xbox.v1.0.2.1'`), and reads the
   launcher version from its `.exe`.
3. Playtime is accumulated in `%LOCALAPPDATA%\GTA6RPC\state.json`.
4. The activity is published over Discord's local IPC pipe, only when the text
   changes (Discord allows about 5 updates per 20 seconds).
5. When both the game and the launcher are closed, the presence is cleared.

The launcher exits when the game starts, so the app remembers the last launcher
it saw and keeps showing its name, version and button during the session.

## Configuration

The installer writes `config.json` next to the executable:

```
%LOCALAPPDATA%\Programs\GTA6RPC\config.json
```

It works as-is for the common setup. Edit it to change texts, buttons or
detection:

| Key | Meaning |
|---|---|
| `client_id` | Discord Application ID. Empty uses the one compiled into the official build. |
| `poll_seconds` | Process scan interval (default 5). |
| `update_seconds` | Minimum time between Discord updates (default 20). |
| `processes` | `fnmatch` patterns (case-insensitive) of the game/engine executables. |
| `project.engine` | Name, URL and version source of the engine. |
| `project.launchers` | Launchers: `name`, `url`, `processes`, `version`. |
| `large_image` | Rich Presence asset name (default `gta6`). |
| `large_text` | Tooltip of the large image. |
| `buttons` | Up to two custom buttons; when empty, engine + launcher are used. |
| `versions.game_build` | How the game build is found. |
| `texts` | Card texts; placeholders `{build}`, `{engine}`, `{launcher}`, `{total}`. |
| `idle.mode` | `clear` hides the card when idle; `idle` shows a waiting card. |

### Version sources

```json
{ "type": "auto" }
```
Default for the game build: reads the versioned folder of the running
executable, or the `game_dir` of a `*.toml` next to the engine.

```json
{ "type": "process" }
```
Reads the PE version of the detected process — used for the launcher, which
exits before the game starts (the value is remembered).

```json
{ "type": "exe", "path": "C:\\...\\launcher.exe" }
```
PE file version of a specific file.

```json
{ "type": "regex", "path": "C:\\...\\AconteseNvidia.toml",
  "pattern": "game_dir\\s*=\\s*'.*?v([\\d.]+)'", "group": 1 }
```
First match of a regular expression in a text file.

```json
{ "type": "json", "path": "C:\\...\\version.json", "key": "build.number" }
```
Value from a JSON file (dot-separated path).

```json
{ "type": "static", "value": "1.0.0" }
```
Fixed value. An empty value hides that field.

`%VARIABLES%` and `~` are expanded. `*`, `?` and `[` in a path work as a glob
and pick the most recent file.

### Custom buttons

```json
"buttons": [
  { "label": "Discord server", "url": "https://discord.gg/your-invite" },
  { "label": "Support", "url": "https://example.com" }
]
```

Maximum 2 buttons, label up to 32 characters, `http(s)` URL only.

## Troubleshooting

| Problem | Fix |
|---|---|
| Card appears but without the image | The Discord application must have an asset named exactly `gta6` (Rich Presence → Art Assets). The release build expects that name. |
| Nothing appears | Discord desktop must be open and logged in; check *Activity Privacy*; start the game after the app. |
| Nothing detected | Check `%LOCALAPPDATA%\GTA6RPC\rpc.log`; when running from source, `python gta6_rpc.py --list-processes` shows the executable names to add to `processes`. |
| Two copies in Task Manager | Normal for a one-file PyInstaller build: one process extracts, the other runs. The single-instance mutex prevents real duplicates. |
| SmartScreen warning | Expected for unsigned executables: *More info → Run anyway*. |
| Antivirus flags the exe | Common false positive with PyInstaller. Build from source if you prefer. |

Logs: `%LOCALAPPDATA%\GTA6RPC\rpc.log`
Playtime: `%LOCALAPPDATA%\GTA6RPC\state.json` (delete it to reset).

## Build from source

Requirements: Windows 10/11, Python 3.8+, Discord desktop.

```bat
python gta6_rpc.py --dry-run --once   :: inspect the payload
python gta6_rpc.py                    :: run in the foreground
```

To build the executable you need your own Discord application (the official
build already embeds one):

1. Create an application at <https://discord.com/developers/applications>.
2. Upload the GTA VI icon as a Rich Presence asset named `gta6`.
3. Build:

```bat
echo YOUR_APPLICATION_ID> .appid
build-exe.bat
```

or set `GTA6_RPC_CLIENT_ID` before running `build-exe.bat`. The ID is written
to a gitignored `build_info.py` and ends up only inside the executable; it is
not part of the repository or the documentation.

The installer is built with [Inno Setup 6](https://jrsoftware.org/isinfo.php):

```bat
ISCC installer\gta6-rpc.iss
```

Output: `release\GTA6-RPC-Setup-<version>.exe`.

## Credits

This project only publishes presence — it contains no game files and does not
modify the game.

- **VIctory** — Xbox Series compatibility layer:
  <https://github.com/trustno1-coder/VIctory-NVIDIA>
- **AconteseNvidia** — launcher for NVIDIA GPUs:
  <https://github.com/Rafa23xz/AconteseNvidia>
- **ScarlettPort** — launcher for AMD GPUs:
  <https://github.com/ZigZagBoi1/ScarlettPort>

## Disclaimer

Not affiliated with Rockstar Games or Take-Two Interactive. GTA and GTA VI are
trademarks of their respective owners. You must own the game; no game assets
are distributed here.

## License

[MIT](LICENSE)
