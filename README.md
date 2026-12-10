# Basalt Launcher

A small Windows GUI for a local [Basalt](https://github.com/jesdga95/basalt) inference server.

## Download

Grab `BasaltLauncher.exe` from the [**Releases**](https://github.com/moonisahmed/Basalt-Launcher/releases) page — a single file, no Python needed. Double-click to run; on first launch it asks for your Basalt folder.

To cut a new release: Actions → **Build Windows exe** → **Run workflow**, and enter a tag like `v1.0.0` in the *Release tag* field. The workflow builds the exe and publishes it as a release. A plain run (no tag) only uploads a build artifact. Pushing a `v*` tag from git also publishes a release.

- Shows the settings from `basalt_config.json` in editable fields (Model / Engine / Server)
- **Save** validates the values and writes them back to `basalt_config.json`, keeping a timestamped `.bak` backup and preserving any keys the app doesn't know about
- **Start** runs `bin\basalt.exe serve --config basalt_config.json` and streams the server output into a log pane
- **Stop** shuts the server down gracefully, falling back to killing the process tree
- Remembers your Basalt folder between runs

## Requirements

- Windows
- Python 3.12+ (standard library only — nothing to install)
- A Basalt install: a folder containing `basalt_config.json` and `bin\basalt.exe`

## Run

```
pythonw basalt_launcher.py
```

On first launch it asks for your Basalt folder. After that it loads it automatically.

Config changes only take effect after a server restart — Basalt reads the file once at startup, and the app reminds you of that when you save while the server is running.

## Headless config check

```
python basalt_launcher.py --check-config path\to\basalt_config.json
```

Prints the values the form would show, or an error if the file is missing or invalid.
