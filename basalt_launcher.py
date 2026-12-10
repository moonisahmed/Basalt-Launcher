#!/usr/bin/env python3
"""Basalt Launcher - a small Windows GUI for a local Basalt server.

Shows the settings from basalt_config.json in editable fields, writes them
back on Save, and can Start / Stop the Basalt server, streaming its output
into a log pane.

Standard library only. Run with:  pythonw basalt_launcher.py
"""

import copy
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

# --------------------------------------------------------------------------
# Config schema: (json key, kind, label, extra)
# kind is one of: "text", "int", "float", "bool", "choice"
# extra for "choice" is the list of allowed values; for "int"/"float" it is
# an optional (min, max) range.
# --------------------------------------------------------------------------

MODEL_FIELDS = [
    ("model", "text", "Model pack", None),
    ("alias", "text", "Alias", None),
    ("gpu", "text", "GPU", None),
    ("kv", "choice", "KV cache", ["fp16", "int8", "nvfp4"]),
    ("max-context", "int", "Max context", (1, None)),
    ("max-running", "int", "Max running", (1, 64)),
    ("vision", "choice", "Vision", ["off", "on", "dynamic"]),
    ("ple-io", "choice", "PLE I/O", ["direct", "ram"]),
    ("fit-max-tokens", "bool", "Fit max tokens", None),
    ("presence-penalty", "float", "Presence penalty", None),
    ("reasoning-budget-tokens", "int", "Reasoning budget tokens", (0, None)),
]

ENGINE_FIELDS = [
    ("resident-experts", "bool", "Resident experts", None),
    ("ram-reserve-mib", "int", "RAM reserve (MiB)", (0, None)),
    ("checkpoint-pool-mib", "int", "Checkpoint pool (MiB)", (0, None)),
    ("vram-reserve-mib", "int", "VRAM reserve (MiB)", (0, None)),
    ("adapt-every", "int", "Adapt every", (1, None)),
    ("adapt-swaps", "int", "Adapt swaps", (0, None)),
    ("adapt-decay", "float", "Adapt decay", (0.0, 1.0)),
]

SERVER_FIELDS = [
    ("host", "text", "Host", None),
    ("port", "int", "Port", (1, 65535)),
    ("open", "bool", "Open browser on start", None),
]

SECTIONS = [
    ("Model", "model", MODEL_FIELDS),
    ("Engine", "engine", ENGINE_FIELDS),
    ("Server", "server", SERVER_FIELDS),
]

CONFIG_NAME = "basalt_config.json"


# --------------------------------------------------------------------------
# Config file handling (no GUI imports - this part is testable headless)
# --------------------------------------------------------------------------

def config_path_for(root):
    return Path(root) / CONFIG_NAME


def exe_path_for(root):
    return Path(root) / "bin" / "basalt.exe"


def load_config(path):
    """Read and parse the config file. Raises ValueError on any problem."""
    path = Path(path)
    if not path.exists():
        raise ValueError(f"Config file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object at the top level.")
    return data


def section_of(config, section):
    """Return the dict a section's fields live in (models[0], engine, server)."""
    if section == "model":
        models = config.get("models")
        if isinstance(models, list) and models and isinstance(models[0], dict):
            return models[0]
        return {}
    value = config.get(section)
    return value if isinstance(value, dict) else {}


def values_from_config(config):
    """Flatten the config into {section: {key: value}} for the form fields."""
    out = {}
    for _title, section, fields in SECTIONS:
        source = section_of(config, section)
        out[section] = {key: source.get(key) for key, _k, _l, _e in fields}
    return out


def validate_and_convert(raw):
    """Convert raw form values (strings / bools) into typed config values.

    raw: {section: {key: str-or-bool-or-None}}
    Returns (typed, errors): typed mirrors raw's shape with converted values
    (None means "leave blank"); errors is a list of human-readable problems.
    """
    typed = {}
    errors = []
    for title, section, fields in SECTIONS:
        typed[section] = {}
        for key, kind, label, extra in fields:
            value = raw.get(section, {}).get(key)
            where = f"{title} > {label}"
            if kind == "bool":
                typed[section][key] = bool(value)
                continue
            if value is None or (isinstance(value, str) and value.strip() == ""):
                typed[section][key] = None  # blank: leave unchanged / omit
                continue
            text = str(value).strip()
            if kind == "text":
                typed[section][key] = text
            elif kind == "choice":
                if text not in extra:
                    errors.append(f"{where}: must be one of {', '.join(extra)} (got '{text}')")
                    typed[section][key] = None
                else:
                    typed[section][key] = text
            elif kind == "int":
                try:
                    number = int(text)
                except ValueError:
                    errors.append(f"{where}: must be a whole number (got '{text}')")
                    typed[section][key] = None
                    continue
                lo, hi = extra if extra else (None, None)
                if (lo is not None and number < lo) or (hi is not None and number > hi):
                    errors.append(f"{where}: must be between {lo} and {hi} (got {number})")
                    typed[section][key] = None
                else:
                    typed[section][key] = number
            elif kind == "float":
                try:
                    number = float(text)
                except ValueError:
                    errors.append(f"{where}: must be a number (got '{text}')")
                    typed[section][key] = None
                    continue
                lo, hi = extra if extra else (None, None)
                if (lo is not None and number < lo) or (hi is not None and number > hi):
                    errors.append(f"{where}: must be between {lo} and {hi} (got {number})")
                    typed[section][key] = None
                else:
                    typed[section][key] = number
    return typed, errors


def apply_values(config, typed):
    """Return a new config dict with the typed values applied.

    Only the known keys are touched; everything else in the file (unknown
    keys, extra sections, "version") is preserved. A typed value of None
    leaves the existing value as-is (and never invents a key).
    """
    new = copy.deepcopy(config)
    for _title, section, fields in SECTIONS:
        target = section_of(new, section)
        if section == "model" and target is not section_of(new, "model"):
            pass  # section_of already returns the live dict when it exists
        if not target and section != "model":
            # Create a missing engine/server section only if a value is set.
            if any(typed[section].get(k) is not None for k, *_ in fields):
                new[section] = {}
                target = new[section]
        if section == "model":
            models = new.get("models")
            if not (isinstance(models, list) and models and isinstance(models[0], dict)):
                if any(typed[section].get(k) is not None for k, *_ in fields):
                    new["models"] = [{}]
                    target = new["models"][0]
                else:
                    continue
        for key, _kind, _label, _extra in fields:
            value = typed[section].get(key)
            if value is not None:
                target[key] = value
    return new


def backup_config(path):
    """Copy the config file to a timestamped .bak beside it. Returns the path."""
    path = Path(path)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.{stamp}.bak")
    shutil.copy2(path, backup)
    return backup


def save_config(path, config):
    """Write the config dict as pretty JSON (2-space indent)."""
    Path(path).write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# Finding the Basalt folder
# --------------------------------------------------------------------------

def app_folder():
    """The folder this app runs from (the exe's folder when frozen)."""
    if getattr(sys, "frozen", False):  # PyInstaller exe
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


def detect_beside_app():
    """If basalt_config.json sits beside the app, that folder wins."""
    folder = app_folder()
    if config_path_for(folder).exists():
        return str(folder)
    return None


# --------------------------------------------------------------------------
# Remembered Basalt folder
# --------------------------------------------------------------------------

def settings_file():
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".basalt-launcher"
    return base / "BasaltLauncher" / "settings.json"


def remember_folder():
    try:
        data = json.loads(settings_file().read_text(encoding="utf-8"))
        folder = data.get("basalt_root")
        if folder and config_path_for(folder).exists():
            return folder
    except Exception:
        pass
    return None


def save_remembered_folder(folder):
    try:
        target = settings_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"basalt_root": str(folder)}), encoding="utf-8")
    except Exception:
        pass  # remembering the folder is a convenience, never fatal


def classify_log_line(line):
    """Return the log-pane tag for a line: 'error', 'warn', or None.

    Critical and error lines win over warnings (Basalt's RAM-critical line
    contains both words).
    """
    low = line.lower()
    if "critical" in low or "error" in low or "failed" in low:
        return "error"
    if "warn" in low:
        return "warn"
    return None


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------

def run_gui():
    import queue
    import signal
    import subprocess
    import threading
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    class Launcher(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title("Basalt Launcher")
            self.geometry("920x720")
            self.minsize(760, 560)

            self.root_folder = None
            self.config = None
            self.proc = None
            self.log_queue = queue.Queue()
            self.vars = {}  # (section, key) -> tk.Variable
            self.dirty = False

            self._build_ui()
            self.protocol("WM_DELETE_WINDOW", self._on_close)

            folder = detect_beside_app() or remember_folder()
            if folder:
                self._set_folder(folder)
            else:
                self.after(150, self._pick_folder)

            self.after(100, self._drain_log)
            self.after(400, self._poll_process)

            if os.environ.get("BASALT_LAUNCHER_SELFTEST") == "1":
                self.after(600, self._selftest_quit)

        # -- UI construction ------------------------------------------------

        def _build_ui(self):
            top = ttk.Frame(self, padding=(10, 8))
            top.pack(fill="x")
            ttk.Label(top, text="Basalt folder:").pack(side="left")
            self.folder_label = ttk.Label(top, text="(none selected)", width=52)
            self.folder_label.pack(side="left", padx=(4, 6))
            ttk.Button(top, text="Change folder...", command=self._pick_folder).pack(side="left")
            self.status_label = ttk.Label(top, text="● Stopped", foreground="#888888")
            self.status_label.pack(side="right")

            form = ttk.Frame(self, padding=(10, 0))
            form.pack(fill="x")
            for title, section, fields in SECTIONS:
                group = ttk.LabelFrame(form, text=title, padding=(8, 6))
                group.pack(fill="x", pady=4)
                for row, (key, kind, label, extra) in enumerate(fields):
                    ttk.Label(group, text=label + ":").grid(row=row, column=0, sticky="e", padx=(0, 8), pady=1)
                    if kind == "bool":
                        var = tk.BooleanVar(value=False)
                        widget = ttk.Checkbutton(group, variable=var)
                        widget.grid(row=row, column=1, sticky="w", pady=1)
                    elif kind == "choice":
                        var = tk.StringVar(value="")
                        widget = ttk.Combobox(group, textvariable=var, values=extra, state="readonly", width=44)
                        widget.grid(row=row, column=1, sticky="w", pady=1)
                    else:
                        var = tk.StringVar(value="")
                        widget = ttk.Entry(group, textvariable=var, width=46)
                        widget.grid(row=row, column=1, sticky="w", pady=1)
                    var.trace_add("write", lambda *_a: self._mark_dirty())
                    self.vars[(section, key)] = var

            buttons = ttk.Frame(self, padding=(10, 6))
            buttons.pack(fill="x")
            self.save_btn = ttk.Button(buttons, text="Save", command=self._save)
            self.save_btn.pack(side="left")
            ttk.Button(buttons, text="Reload", command=self._reload).pack(side="left", padx=6)
            self.start_btn = ttk.Button(buttons, text="▶ Start server", command=self._start)
            self.start_btn.pack(side="left", padx=(16, 6))
            self.stop_btn = ttk.Button(buttons, text="■ Stop server", command=self._stop, state="disabled")
            self.stop_btn.pack(side="left")
            ttk.Button(buttons, text="Clear log", command=self._clear_log).pack(side="right")
            self.saved_label = ttk.Label(buttons, text="")
            self.saved_label.pack(side="right", padx=8)

            log_frame = ttk.LabelFrame(self, text="Server output", padding=(6, 4))
            log_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
            self.log = tk.Text(log_frame, font=("Consolas", 9), bg="#111111", fg="#dddddd",
                               insertbackground="#dddddd", wrap="word", state="disabled")
            self.log.tag_config("warn", foreground="#f0c420")
            self.log.tag_config("error", foreground="#ff6b6b")
            self.log.pack(fill="both", expand=True)

        # -- folder / loading ------------------------------------------------

        def _pick_folder(self):
            chosen = filedialog.askdirectory(title="Select your Basalt folder (contains basalt_config.json)")
            if chosen:
                self._set_folder(chosen)

        def _set_folder(self, folder):
            self.root_folder = folder
            self.folder_label.config(text=folder)
            save_remembered_folder(folder)
            self._load()

        def _load(self):
            if not self.root_folder:
                return
            try:
                self.config = load_config(config_path_for(self.root_folder))
            except ValueError as exc:
                messagebox.showerror("Basalt Launcher", str(exc))
                self.config = None
                return
            values = values_from_config(self.config)
            for (_title, section, fields) in SECTIONS:
                for key, kind, _label, _extra in fields:
                    var = self.vars[(section, key)]
                    value = values[section].get(key)
                    if kind == "bool":
                        var.set(bool(value))
                    else:
                        var.set("" if value is None else str(value))
            self.dirty = False
            self._log_line(f"Loaded {config_path_for(self.root_folder)}")

        def _reload(self):
            if self.dirty and not messagebox.askyesno(
                    "Basalt Launcher", "You have unsaved changes. Reload from disk anyway?"):
                return
            self._load()

        # -- saving -----------------------------------------------------------

        def _mark_dirty(self):
            self.dirty = True

        def _collect_raw(self):
            raw = {}
            for _title, section, fields in SECTIONS:
                raw[section] = {}
                for key, kind, _label, _extra in fields:
                    var = self.vars[(section, key)]
                    raw[section][key] = var.get() if kind == "bool" else var.get()
            return raw

        def _save(self):
            if not self.root_folder or self.config is None:
                messagebox.showwarning("Basalt Launcher", "Load a config first (pick the Basalt folder).")
                return
            typed, errors = validate_and_convert(self._collect_raw())
            if errors:
                messagebox.showerror("Basalt Launcher",
                                     "Nothing was saved. Please fix:\n\n" + "\n".join(errors))
                return
            path = config_path_for(self.root_folder)
            try:
                backup = backup_config(path)
                new_config = apply_values(self.config, typed)
                save_config(path, new_config)
                self.config = new_config
            except OSError as exc:
                messagebox.showerror("Basalt Launcher", f"Could not save: {exc}")
                return
            self.dirty = False
            note = f"Saved at {datetime.now().strftime('%H:%M:%S')} (backup: {backup.name})"
            if self.proc and self.proc.poll() is None:
                note += " — restart the server to apply."
            self.saved_label.config(text=note)
            self._log_line(note)

        # -- server process ----------------------------------------------------

        def _start(self):
            if not self.root_folder:
                messagebox.showwarning("Basalt Launcher", "Pick the Basalt folder first.")
                return
            exe = exe_path_for(self.root_folder)
            if not exe.exists():
                messagebox.showerror("Basalt Launcher", f"Not found: {exe}")
                return
            if self.dirty and not messagebox.askyesno(
                    "Basalt Launcher", "You have unsaved config changes. Start with the config on disk?"):
                return
            cmd = [str(exe), "serve", "--config", str(config_path_for(self.root_folder))]
            self._log_line("Starting: " + " ".join(cmd))
            try:
                self.proc = subprocess.Popen(
                    cmd, cwd=self.root_folder,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, bufsize=1,
                    creationflags=CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                )
            except OSError as exc:
                messagebox.showerror("Basalt Launcher", f"Could not start Basalt: {exc}")
                self.proc = None
                return
            threading.Thread(target=self._read_output, args=(self.proc,), daemon=True).start()
            self._set_running_ui(True)

        def _read_output(self, proc):
            try:
                for line in proc.stdout:
                    self.log_queue.put(line.rstrip("\n"))
            except Exception:
                pass

        def _stop(self):
            proc = self.proc
            if not proc or proc.poll() is not None:
                return
            self._log_line("Stopping Basalt...")
            try:
                if os.name == "nt" and hasattr(signal, "CTRL_BREAK_EVENT"):
                    os.kill(proc.pid, signal.CTRL_BREAK_EVENT)
                else:
                    proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=5)
            except Exception:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                   capture_output=True)
                else:
                    proc.kill()
                try:
                    proc.wait(timeout=5)
                except Exception:
                    pass
            self._log_line("Basalt stopped.")
            self.proc = None
            self._set_running_ui(False)

        def _poll_process(self):
            if self.proc and self.proc.poll() is not None:
                code = self.proc.returncode
                self._log_line(f"Basalt exited (code {code}).")
                self.proc = None
                self._set_running_ui(False)
            self.after(400, self._poll_process)

        def _set_running_ui(self, running):
            if running:
                pid = self.proc.pid if self.proc else "?"
                self.status_label.config(text=f"● Running (PID {pid})", foreground="#2e9e4f")
                self.start_btn.config(state="disabled")
                self.stop_btn.config(state="normal")
            else:
                self.status_label.config(text="● Stopped", foreground="#888888")
                self.start_btn.config(state="normal")
                self.stop_btn.config(state="disabled")

        # -- log pane -----------------------------------------------------------

        def _drain_log(self):
            lines = []
            while True:
                try:
                    lines.append(self.log_queue.get_nowait())
                except queue.Empty:
                    break
            if lines:
                self._append_log("\n".join(lines) + "\n")
            self.after(100, self._drain_log)

        def _append_log(self, text):
            self.log.config(state="normal")
            for line in text.splitlines(True):
                tag = classify_log_line(line)
                if tag:
                    self.log.insert("end", line, tag)
                else:
                    self.log.insert("end", line)
            self.log.see("end")
            self.log.config(state="disabled")

        def _log_line(self, text):
            self._append_log(text + "\n")

        def _clear_log(self):
            self.log.config(state="normal")
            self.log.delete("1.0", "end")
            self.log.config(state="disabled")

        # -- closing --------------------------------------------------------------

        def _on_close(self):
            if self.proc and self.proc.poll() is None:
                if not messagebox.askyesno(
                        "Basalt Launcher", "Basalt is still running. Stop it and exit?"):
                    return
                self._stop()
            self.destroy()

        def _selftest_quit(self):
            # Headless smoke test: build the UI, then quit cleanly.
            print("SELFTEST OK: window built, config loaded =", self.config is not None)
            if self.proc and self.proc.poll() is None:
                self._stop()
            self.destroy()

    Launcher().mainloop()


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--check-config":
        # Headless check: python basalt_launcher.py --check-config <path>
        try:
            config = load_config(sys.argv[2])
        except (ValueError, IndexError) as exc:
            print(f"ERROR: {exc}")
            return 1
        print(json.dumps(values_from_config(config), indent=2, default=str))
        return 0
    run_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
