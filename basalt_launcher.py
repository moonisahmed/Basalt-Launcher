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
    ("resident-budget-gib", "float", "Resident budget (GiB)", (0.0, None)),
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

# Basalt mark (mark.svg) rendered to a 128px PNG, embedded so the single
# file needs no asset files. Used for the header logo and window icon.
LOGO_PNG_B64 = (
    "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"
    "/9YJTqXnxGLUAAAAAElFTkSuQmCC"
)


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
            self._setup_theme()
            self.configure(bg="#0E1114")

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
                delay = int(os.environ.get("BASALT_LAUNCHER_SELFTEST_MS", "600"))
                self.after(delay, self._selftest_quit)

        # -- theme ------------------------------------------------------------

        def _setup_theme(self):
            # Palette taken from Basalt's own dashboard and mark: near-black
            # background, basalt-grey panels, ember orange accent.
            BG = "#0E1114"
            PANEL = "#1A2129"
            FIELD = "#161C23"
            BORDER = "#2C353E"
            TEXT = "#E8EDF2"
            MUTED = "#8B98A5"
            ACCENT = "#F2662B"
            style = ttk.Style(self)
            style.theme_use("clam")
            style.configure(".", background=BG, foreground=TEXT,
                            fieldbackground=FIELD, bordercolor=BORDER,
                            lightcolor=BORDER, darkcolor=BORDER,
                            troughcolor=FIELD, font=("Segoe UI", 9))
            style.configure("TFrame", background=BG)
            style.configure("TLabel", background=BG, foreground=TEXT)
            style.configure("Muted.TLabel", foreground=MUTED)
            style.configure("Title.TLabel", font=("Segoe UI", 14, "bold"))
            style.configure("TLabelframe", background=BG, bordercolor=BORDER)
            style.configure("TLabelframe.Label", background=BG, foreground=MUTED,
                            font=("Segoe UI", 9, "bold"))
            style.configure("TEntry", fieldbackground=FIELD, foreground=TEXT,
                            insertcolor=TEXT, padding=3)
            style.configure("TCombobox", fieldbackground=FIELD, foreground=TEXT,
                            background=FIELD, padding=3, arrowcolor=TEXT)
            style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
                      foreground=[("readonly", TEXT)])
            self.option_add("*TCombobox*Listbox.background", FIELD)
            self.option_add("*TCombobox*Listbox.foreground", TEXT)
            self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
            self.option_add("*TCombobox*Listbox.selectForeground", "#0E1114")
            style.configure("TCheckbutton", background=BG, foreground=TEXT,
                            indicatorbackground=FIELD, indicatorforeground=TEXT)
            style.map("TCheckbutton", background=[("active", BG)])
            style.configure("TButton", background=PANEL, foreground=TEXT,
                            bordercolor=BORDER, padding=(10, 4), focusthickness=0)
            style.map("TButton", background=[("active", "#242E38"),
                                             ("disabled", BG)],
                      foreground=[("disabled", MUTED)])
            style.configure("Accent.TButton", background=ACCENT, foreground="#16100B",
                            font=("Segoe UI", 9, "bold"))
            style.map("Accent.TButton", background=[("active", "#FF7A3D"),
                                                    ("disabled", BG)],
                      foreground=[("disabled", MUTED)])
            style.configure("Stop.TButton", foreground="#FF6B6B")
            style.map("Stop.TButton", foreground=[("disabled", MUTED)])

        # -- UI construction ------------------------------------------------

        def _build_ui(self):
            header = ttk.Frame(self, padding=(12, 10, 12, 2))
            header.pack(fill="x")
            self.logo_img = tk.PhotoImage(data=LOGO_PNG_B64).subsample(3, 3)
            self.iconphoto(True, self.logo_img)
            ttk.Label(header, image=self.logo_img).pack(side="left", padx=(0, 10))
            titles = ttk.Frame(header)
            titles.pack(side="left")
            ttk.Label(titles, text="Basalt Launcher", style="Title.TLabel").pack(anchor="w")
            ttk.Label(titles, text="Local Basalt server control",
                      style="Muted.TLabel").pack(anchor="w")
            self.status_label = ttk.Label(header, text="● Stopped", foreground="#8B98A5",
                                          font=("Segoe UI", 10, "bold"))
            self.status_label.pack(side="right")

            top = ttk.Frame(self, padding=(12, 4, 12, 6))
            top.pack(fill="x")
            ttk.Label(top, text="Basalt folder:", style="Muted.TLabel").pack(side="left")
            self.folder_label = ttk.Label(top, text="(none selected)", width=52)
            self.folder_label.pack(side="left", padx=(4, 6))
            ttk.Button(top, text="Change folder...", command=self._pick_folder).pack(side="left")

            form = ttk.Frame(self, padding=(12, 0))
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
                        choices = extra if isinstance(extra, list) else []
                        widget = ttk.Combobox(group, textvariable=var, values=choices, state="readonly", width=44)
                        widget.grid(row=row, column=1, sticky="w", pady=1)
                    else:
                        var = tk.StringVar(value="")
                        widget = ttk.Entry(group, textvariable=var, width=46)
                        widget.grid(row=row, column=1, sticky="w", pady=1)
                    var.trace_add("write", lambda *_a: self._mark_dirty())
                    self.vars[(section, key)] = var

            buttons = ttk.Frame(self, padding=(12, 8))
            buttons.pack(fill="x")
            self.save_btn = ttk.Button(buttons, text="Save", command=self._save)
            self.save_btn.pack(side="left")
            ttk.Button(buttons, text="Reload", command=self._reload).pack(side="left", padx=6)
            self.start_btn = ttk.Button(buttons, text="▶ Start server", command=self._start,
                                        style="Accent.TButton")
            self.start_btn.pack(side="left", padx=(16, 6))
            self.stop_btn = ttk.Button(buttons, text="■ Stop server", command=self._stop,
                                       state="disabled", style="Stop.TButton")
            self.stop_btn.pack(side="left")
            ttk.Button(buttons, text="Clear log", command=self._clear_log).pack(side="right")
            self.saved_label = ttk.Label(buttons, text="", style="Muted.TLabel")
            self.saved_label.pack(side="right", padx=8)

            log_frame = ttk.LabelFrame(self, text="Server output", padding=(6, 4))
            log_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))
            self.log = tk.Text(log_frame, font=("Consolas", 9), bg="#090C0F", fg="#C7D0D9",
                               insertbackground="#C7D0D9", wrap="word", state="disabled",
                               borderwidth=0, highlightthickness=0)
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
                self.status_label.config(text=f"● Running (PID {pid})", foreground="#3FB96B")
                self.start_btn.config(state="disabled")
                self.stop_btn.config(state="normal")
            else:
                self.status_label.config(text="● Stopped", foreground="#8B98A5")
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
