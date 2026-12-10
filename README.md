# Basalt Launcher

A small Windows GUI for a local [Basalt](https://github.com/jesdga95/basalt) inference server, styled after Basalt's own dashboard — dark theme, ember accent, and the Basalt mark as its logo and icon.

![Basalt Launcher running a local Basalt server](<img width="915" height="888" alt="image" src="https://github.com/user-attachments/assets/c621b640-8cde-44f5-973a-f2e0f01a2bea" />
)

- Shows the settings from `basalt_config.json` in editable fields (Model / Engine / Server)
- **Save** validates the values and writes them back to `basalt_config.json`, keeping a timestamped `.bak` backup and preserving any keys the app doesn't know about
- **Start** runs `bin\basalt.exe serve --config basalt_config.json` invisibly — no console window — and streams the server output into a log pane, with warnings in amber and errors in red
- **Stop** shuts the server down gracefully, falling back to killing the process tree
- Drop the exe in the Basalt folder and it finds the config by itself; anywhere else, it remembers the folder you picked last time

## Download

Grab `BasaltLauncher.exe` from the [**Releases**](https://github.com/moonisahmed/Basalt-Launcher/releases) page — a single file, no Python needed. Double-click to run.

To cut a new release: Actions → **Build Windows exe** → **Run workflow**. Type a tag like `v1.0.2` in the *Release tag* field, or leave it blank and the workflow generates one (`v1.0.<run number>`). Either way the build publishes a release with the exe attached. Pushes to `main` only upload a build artifact; pushing a `v*` tag from git also publishes a release.

## Requirements (running from source)

- Windows
- Python 3.12+ (standard library only — nothing to install)
- A Basalt install: a folder containing `basalt_config.json` and `bin\basalt.exe`

## Run from source

```
pythonw basalt_launcher.py
```

## Build the exe yourself

Double-click `build.bat` — it installs PyInstaller and produces `dist\BasaltLauncher.exe`, using `icon.ico` for the exe icon when present. The GitHub Actions workflow runs the same build in the cloud.

## Headless config check

```
python basalt_launcher.py --check-config path\to\basalt_config.json
```

Prints the values the form would show, or an error if the file is missing or invalid.
