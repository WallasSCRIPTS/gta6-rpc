#!/usr/bin/env python3
"""GTA VI — Discord Rich Presence.

Publishes a Discord Rich Presence card while GTA VI is running through the
VIctory compatibility layer:

    Playing GTA VI · Build 1.0.2.1
    Engine VIctory · Launcher AconteseNvidia 0.2.4.0

with the GTA VI icon and two buttons pointing at the engine and launcher
repositories. Standard library only.

    python gta6_rpc.py --dry-run --once   # print the payload, no Discord
    python gta6_rpc.py                    # run in the foreground
    python gta6_rpc.py --list-processes   # list running executables
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import fnmatch
import glob
import json
import os
import re
import sys
import time

try:
    from .discord_ipc import DiscordIPC, DiscordIPCError
except ImportError:  # run as a script
    from discord_ipc import DiscordIPC, DiscordIPCError

try:  # generated at build time, never committed
    from .build_info import CLIENT_ID_B64
except ImportError:
    try:
        from build_info import CLIENT_ID_B64
    except ImportError:
        CLIENT_ID_B64 = ""

if sys.platform == "win32":
    from ctypes import wintypes

APP_NAME = "GTA VI Rich Presence"
APP_VERSION = "1.0.2"

if getattr(sys, "frozen", False):
    # PyInstaller bundle: __file__ points inside the bundle, the exe is here.
    SCRIPT_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")

DEFAULTS = {
    "client_id": "",
    "poll_seconds": 5,
    "update_seconds": 20,
    "processes": [
        "victory.exe",
        "game_scarlett_master.exe",
    ],
    "project": {
        "engine": {
            "name": "VIctory",
            "url": "https://github.com/trustno1-coder/VIctory-NVIDIA",
            "version": {"type": "static", "value": ""},
        },
        "launchers": [
            {
                "name": "AconteseNvidia",
                "url": "https://github.com/Rafa23xz/AconteseNvidia",
                "processes": ["AconteseNvidia.exe", "AconteseNvidia.gta6-rpc-original.exe"],
                "version": {"type": "process"},
            },
            {
                "name": "ScarlettPort",
                "url": "https://github.com/ZigZagBoi1/ScarlettPort",
                "processes": ["ScarlettPort.exe", "ScarlettPort.gta6-rpc-original.exe", "*scarlett*port*.exe"],
                "version": {"type": "process"},
            },
        ],
    },
    "large_image": "gta6",
    "large_text": "GTA VI",
    "small_image": "",
    "small_text": "",
    "buttons": [],
    "versions": {
        "game_build": {"type": "auto"},
    },
    "texts": {
        "playing": "Playing GTA VI",
        "launcher_open": "Launcher open",
        "waiting": "Waiting for the game",
        "build": "Build {build}",
        "engine": "Engine {engine}",
        "launcher": "Launcher {launcher}",
    },
    "idle": {"mode": "clear", "details": "Not playing", "state": "Waiting for GTA VI"},
    "state_file": "%LOCALAPPDATA%/GTA6RPC/state.json",
    "log_file": "%LOCALAPPDATA%/GTA6RPC/rpc.log",
}

MAX_TEXT = 128
MAX_LABEL = 32


def resource_path(name):
    """A file bundled into the exe (PyInstaller extracts it to _MEIPASS)."""
    base = getattr(sys, "_MEIPASS", SCRIPT_DIR)
    return os.path.join(base, name)


def find_config(explicit):
    if explicit:
        return os.path.abspath(explicit)
    for candidate in (
        os.path.join(SCRIPT_DIR, "config.json"),
        os.path.abspath("config.json"),
    ):
        if os.path.isfile(candidate):
            return candidate
    return CONFIG_PATH


# --------------------------------------------------------------------------- #
# logging
# --------------------------------------------------------------------------- #
_log_path = None
_log_dir_ready = False
_last_log = {}


def log(message):
    stamp = time.strftime("%H:%M:%S")
    try:
        if sys.stderr is not None:
            print("%s %s" % (stamp, message), file=sys.stderr, flush=True)
    except Exception:
        pass
    if not _log_path:
        return
    global _log_dir_ready
    try:
        if not _log_dir_ready:
            os.makedirs(os.path.dirname(_log_path) or ".", exist_ok=True)
            _log_dir_ready = True
        if os.path.isfile(_log_path) and os.path.getsize(_log_path) > 1_000_000:
            os.replace(_log_path, _log_path + ".1")
        with open(_log_path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d ") + stamp + " " + message + "\n")
    except OSError:
        pass


def emit(text):
    """Print when a console exists, otherwise append to the log."""
    try:
        if sys.stdout is not None:
            print(text, flush=True)
            return
    except Exception:
        pass
    log(text)


def log_throttled(key, message, interval=60.0):
    now = time.time()
    if now - _last_log.get(key, 0.0) < interval:
        return
    _last_log[key] = now
    log(message)


def fatal(message, code=2):
    """Log a setup error and, in the built exe, show it in a message box."""
    log(message)
    if getattr(sys, "frozen", False) and sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)
        except Exception:
            pass
    return code


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def expand(path):
    if not path:
        return ""
    return os.path.expanduser(os.path.expandvars(path))


def clip(text, limit=MAX_TEXT):
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def deep_merge(base, extra):
    out = dict(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def builtin_client_id():
    """Application ID compiled into the distributed build (not in the repo)."""
    raw = os.environ.get("GTA6_RPC_CLIENT_ID", "").strip()
    if raw:
        return raw
    if not CLIENT_ID_B64:
        return ""
    try:
        return base64.b64decode(CLIENT_ID_B64).decode("ascii").strip()
    except Exception:
        return ""


def resolve_client_id(config):
    configured = str(config.get("client_id") or "").strip()
    if configured:
        return configured
    return builtin_client_id()


# --------------------------------------------------------------------------- #
# process detection (Windows toolhelp; no psutil)
# --------------------------------------------------------------------------- #
def snapshot_processes():
    """Return [(exe_name, pid)] for every running process."""
    if sys.platform != "win32":
        return []

    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return []

    found = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            found.append((entry.szExeFile, int(entry.th32ProcessID)))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return found


def process_path(pid):
    """Full image path of a running process, or '' when unavailable."""
    if sys.platform != "win32" or not pid:
        return ""

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def find_process(processes, patterns, exclude=()):
    """First (exe_name, pid) matching any fnmatch pattern, case-insensitive."""
    excluded = {str(name).lower() for name in exclude if name}
    for pattern in patterns or []:
        pattern = str(pattern).lower()
        for name, pid in processes:
            if not name or name.lower() in excluded:
                continue
            if fnmatch.fnmatchcase(name.lower(), pattern):
                return name, pid
    return None


def match_process(processes, patterns):
    found = find_process(processes, patterns)
    return found[0] if found else None


# --------------------------------------------------------------------------- #
# version sources
# --------------------------------------------------------------------------- #
def read_exe_version(path):
    """PE FileVersion, e.g. '1.0.0.1234'."""
    if sys.platform != "win32" or not os.path.isfile(path):
        return None

    version = ctypes.WinDLL("version", use_last_error=True)
    version.GetFileVersionInfoSizeW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version.GetFileVersionInfoW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    version.GetFileVersionInfoW.restype = wintypes.BOOL
    version.VerQueryValueW.argtypes = [
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.UINT),
    ]
    version.VerQueryValueW.restype = wintypes.BOOL

    dummy = wintypes.DWORD()
    size = version.GetFileVersionInfoSizeW(path, ctypes.byref(dummy))
    if not size:
        return None

    buffer = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, buffer):
        return None

    pointer = ctypes.c_void_p()
    length = wintypes.UINT()
    if not version.VerQueryValueW(
        buffer, "\\", ctypes.byref(pointer), ctypes.byref(length)
    ):
        return None
    if not pointer.value:
        return None

    # VS_FIXEDFILEINFO: 13 DWORDs; dwFileVersionMS=2, dwFileVersionLS=3.
    fields = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
    ms, ls = fields[2], fields[3]
    return "%d.%d.%d.%d" % (
        (ms >> 16) & 0xFFFF,
        ms & 0xFFFF,
        (ls >> 16) & 0xFFFF,
        ls & 0xFFFF,
    )


def read_json_value(path, key):
    with open(path, encoding="utf-8-sig") as fh:
        node = json.load(fh)
    if key:
        for part in key.split("."):
            node = node[int(part)] if isinstance(node, list) else node[part]
    return node if isinstance(node, (str, int, float)) else json.dumps(node)


def read_regex_value(path, pattern, group=1):
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    found = re.search(pattern, text)
    return found.group(group) if found else None


def version_from_text(text):
    """Last dotted number in a string: 'GTA6.Xbox.v1.0.2.1' -> '1.0.2.1'."""
    if not text:
        return None
    matches = re.findall(r"(\d+(?:\.\d+)+)", str(text))
    return matches[-1] if matches else None


def read_toml_game_dir(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    found = re.search(
        r"""(?im)^\s*game_dir\s*=\s*['"]([^'"]+)['"]""",
        text,
    )
    return found.group(1) if found else None


def auto_game_build(image_path):
    """Derive the game build from the running executable.

    Two layouts are covered:

    * the game's own folder is versioned (``...\\GTA6.Xbox.v1.0.2.1``);
    * the engine sits in ``<launcher>\\engine\\victory.exe`` and the launcher
      keeps the game path in a ``*.toml`` next to it (``game_dir = '...v1.0.2.1'``).
    """
    if not image_path:
        return None

    directory = os.path.dirname(image_path)
    guess = version_from_text(os.path.basename(directory))
    if guess:
        return guess

    for _ in range(4):
        try:
            entries = os.listdir(directory)
        except OSError:
            entries = []
        for name in entries:
            if not name.lower().endswith(".toml"):
                continue
            game_dir = read_toml_game_dir(os.path.join(directory, name))
            if not game_dir:
                continue
            guess = version_from_text(os.path.basename(game_dir.rstrip("\\/")))
            if guess:
                return guess
        parent = os.path.dirname(directory)
        if parent == directory:
            break
        directory = parent
    return None


def resolve_version(spec, image_path=""):
    if not spec:
        return None

    kind = str(spec.get("type") or "static").lower()
    if kind == "static":
        value = spec.get("value")
        return None if value in (None, "") else str(value)
    if kind in ("auto", "auto_build"):
        return auto_game_build(image_path)
    if kind == "process":
        return read_exe_version(image_path) if image_path else None

    path = expand(spec.get("path", ""))
    if any(ch in path for ch in "*?["):
        # Launcher folders carry their version (AconteseNvidia-v0.2.4), so a
        # glob keeps the config working after an update.
        try:
            matches = glob.glob(path)
        except OSError:
            matches = []

        def _mtime(item):
            try:
                return os.path.getmtime(item)
            except OSError:
                return 0.0

        matches.sort(key=_mtime, reverse=True)
        path = matches[0] if matches else ""
    if not path or not os.path.isfile(path):
        return None

    try:
        if kind in ("exe", "exe_file_version", "file_version"):
            return read_exe_version(path)
        if kind == "json":
            return read_json_value(path, str(spec.get("key") or ""))
        if kind == "regex":
            return read_regex_value(
                path, str(spec.get("pattern") or ""), int(spec.get("group", 1))
            )
        if kind in ("text", "line"):
            with open(path, encoding="utf-8-sig", errors="replace") as fh:
                return fh.readline().strip()
    except (OSError, ValueError, KeyError, IndexError, re.error):
        return None
    return None


# --------------------------------------------------------------------------- #
# local state (last launcher seen)
# --------------------------------------------------------------------------- #
class LocalState:
    def __init__(self, path):
        self.path = path
        self.last_launcher = ""
        self.last_launcher_version = ""
        self.dirty = False
        self._last_save = time.time()
        self._load()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            self.last_launcher = str(data.get("last_launcher") or "")
            self.last_launcher_version = str(data.get("last_launcher_version") or "")
        except (OSError, ValueError, TypeError):
            pass

    def maybe_save(self, now):
        if self.dirty and now - self._last_save >= 30:
            self.save()

    def save(self):
        try:
            directory = os.path.dirname(self.path) or "."
            os.makedirs(directory, exist_ok=True)
            temp = self.path + ".tmp"
            with open(temp, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "last_launcher": self.last_launcher,
                        "last_launcher_version": self.last_launcher_version,
                        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    },
                    fh,
                    indent=2,
                )
            os.replace(temp, self.path)
            self.dirty = False
            self._last_save = time.time()
        except OSError as exc:
            log_throttled("state", "state: cannot save %s (%s)" % (self.path, exc))


# --------------------------------------------------------------------------- #
# app
# --------------------------------------------------------------------------- #
class PresenceApp:
    def __init__(self, config, args):
        self.config = config
        self.args = args
        self.state = LocalState(expand(config["state_file"]))
        self.ipc = None
        self.session_start = None
        self.launcher_start = None
        self.playing = False
        self.last_payload = None
        self.last_sent = 0.0
        self.last_connect_attempt = 0.0
        self.last_reported_error = None
        self._version_cache = {}

    # -- versions ----------------------------------------------------------
    def version(self, spec, now, image_path=""):
        if not spec:
            return None
        key = json.dumps([spec, image_path or ""], sort_keys=True)
        cached = self._version_cache.get(key)
        if cached and now - cached[0] < 60:
            return cached[1]

        value = resolve_version(spec, image_path)
        if value is not None:
            value = clip(str(value).strip(), 48) or None
        self._version_cache[key] = (now, value)
        return value

    # -- project -----------------------------------------------------------
    @property
    def project(self):
        return self.config.get("project") or {}

    def launchers(self):
        return [entry for entry in (self.project.get("launchers") or []) if entry]

    @staticmethod
    def launcher_processes(entry):
        patterns = list(entry.get("processes") or [])
        # Existing user configs from before the wrapper was introduced must
        # still detect the renamed, original launcher without being rewritten.
        for name in ("AconteseNvidia", "ScarlettPort"):
            if any(str(pattern).lower() == (name + ".exe").lower()
                   for pattern in patterns):
                backup = name + ".gta6-rpc-original.exe"
                if not any(str(pattern).lower() == backup.lower()
                           for pattern in patterns):
                    patterns.append(backup)
        return patterns

    def remembered_launcher(self):
        name = self.state.last_launcher
        if not name:
            return None
        for entry in self.launchers():
            if entry.get("name") == name:
                return entry
        return None

    def default_launcher(self):
        launchers = self.launchers()
        return launchers[0] if launchers else None

    # -- activity ----------------------------------------------------------
    def build_activity(self, playing, launcher_running, now,
                       game_path="", launcher_path=""):
        texts = self.config["texts"]
        engine = self.project.get("engine") or {}

        active_launcher = launcher_running
        if active_launcher is None and playing:
            active_launcher = self.remembered_launcher() or self.default_launcher()

        if not playing and launcher_running is None:
            idle = self.config["idle"]
            if str(idle.get("mode", "clear")).lower() != "idle":
                return None
            activity = {
                "details": clip(idle.get("details") or "Not playing"),
                "state": clip(idle.get("state") or "Waiting"),
            }
            self._apply_assets(activity, None)
            return activity

        build = self.version(
            (self.config.get("versions") or {}).get("game_build"), now, game_path
        )
        engine_name = str(engine.get("name") or "").strip()
        engine_version = self.version(engine.get("version"), now)
        launcher_name = str((active_launcher or {}).get("name") or "").strip()

        launcher_version = None
        if active_launcher:
            live_path = launcher_path if active_launcher is launcher_running else ""
            launcher_version = self.version(
                active_launcher.get("version"), now, live_path
            )
            if not launcher_version:
                launcher_version = self.state.last_launcher_version or None

        if playing:
            details = [texts["playing"]]
            if build:
                details.append(texts["build"].format(build=build))
            start = self.session_start
        else:
            details = [texts["launcher_open"]]
            start = self.launcher_start

        state_parts = []
        if engine_name:
            label = engine_name + (" " + engine_version if engine_version else "")
            state_parts.append(texts["engine"].format(engine=label))
        if launcher_name:
            label = launcher_name + (" " + launcher_version if launcher_version else "")
            state_parts.append(texts["launcher"].format(launcher=label))
        if not playing:
            state_parts.append(texts["waiting"])

        activity = {"details": clip(" · ".join(part for part in details if part))}
        state = clip(" · ".join(part for part in state_parts if part))
        if state:
            activity["state"] = state
        if start:
            activity["timestamps"] = {"start": int(start * 1000)}

        self._apply_assets(activity, build)
        buttons = self.buttons(active_launcher)
        if buttons:
            activity["buttons"] = buttons
        return activity

    def _apply_assets(self, activity, build):
        assets = {}
        large = self.config.get("large_image")
        if large:
            assets["large_image"] = large
            text = self.config.get("large_text") or ""
            if build:
                text = (text + " · Build " + build) if text else "Build " + build
            if text:
                assets["large_text"] = clip(text)

        small = self.config.get("small_image")
        if small:
            assets["small_image"] = small
            text = self.config.get("small_text") or ""
            if text:
                assets["small_text"] = clip(text)

        if assets:
            activity["assets"] = assets

    def buttons(self, launcher):
        configured = self.config.get("buttons") or []
        if configured:
            return self._normalize_buttons(configured)

        out = []
        engine = self.project.get("engine") or {}
        if engine.get("url"):
            out.append(
                {"label": "Engine — %s" % (engine.get("name") or "engine"), "url": engine["url"]}
            )
        if launcher and launcher.get("url"):
            out.append(
                {"label": "Launcher — %s" % (launcher.get("name") or "launcher"), "url": launcher["url"]}
            )
        return self._normalize_buttons(out)

    def _normalize_buttons(self, buttons):
        result = []
        for button in buttons:
            label = str(button.get("label") or "").strip()
            url = str(button.get("url") or "").strip()
            if not label or not url.startswith(("http://", "https://")):
                log_throttled(
                    "button:" + url,
                    "config: ignored button (invalid label/URL): %r" % (button,),
                    600,
                )
                continue
            result.append({"label": clip(label, MAX_LABEL), "url": url})
        return result[:2]

    # -- loop --------------------------------------------------------------
    def tick(self):
        now = time.time()

        processes = snapshot_processes()
        own_name = os.path.basename(sys.executable)
        game_hit = find_process(
            processes, self.config.get("processes") or [], (own_name,)
        )
        game = game_hit[0] if game_hit else None
        playing = game is not None
        game_path = process_path(game_hit[1]) if game_hit else ""

        launcher_running = None
        launcher_path = ""
        for entry in self.launchers():
            hit = find_process(processes, self.launcher_processes(entry), (own_name,))
            if hit:
                launcher_running = entry
                launcher_path = process_path(hit[1])
                break

        if launcher_running is not None:
            name = str(launcher_running.get("name") or "")
            if name and name != self.state.last_launcher:
                self.state.last_launcher = name
                self.state.last_launcher_version = ""
                self.state.dirty = True
                log("launcher detected: %s" % name)
            if not self.state.last_launcher_version:
                version = resolve_version(launcher_running.get("version"), launcher_path)
                if version:
                    self.state.last_launcher_version = clip(str(version), 48)
                    self.state.dirty = True
            if self.launcher_start is None:
                self.launcher_start = now
        else:
            self.launcher_start = None

        if playing:
            if not self.playing:
                self.session_start = now
                log("GTA VI started (%s)" % game)
        else:
            self.session_start = None
            if self.playing:
                log("GTA VI stopped")

        self.playing = playing
        self.state.maybe_save(now)

        activity = self.build_activity(
            playing, launcher_running, now, game_path, launcher_path
        )

        if self.args.dry_run:
            payload = {
                "detect": {
                    "playing": playing,
                    "game": game,
                    "game_path": game_path or None,
                    "launcher": (launcher_running or {}).get("name"),
                    "last_launcher": self.state.last_launcher or None,
                    "last_launcher_version": self.state.last_launcher_version or None,
                },
                "activity": activity,
            }
            emit(json.dumps(payload, ensure_ascii=False, indent=2))
            return

        self.publish(activity, now)

    def publish(self, activity, now):
        if not self.ensure_ipc(now):
            return

        if self.ipc.last_error and self.ipc.last_error != self.last_reported_error:
            self.last_reported_error = self.ipc.last_error
            log("Discord rejected the presence: %s" % self.ipc.last_error)

        payload = json.dumps(activity, sort_keys=True, ensure_ascii=False)
        changed = payload != self.last_payload
        if not changed and now - self.last_sent < self.config["update_seconds"]:
            return
        if activity is None and self.last_payload == "null":
            return

        try:
            self.ipc.set_activity(activity)
        except DiscordIPCError as exc:
            log_throttled("send", "Discord: %s" % exc, 30)
            self.last_payload = None
            return

        self.last_payload = payload
        self.last_sent = now
        if changed:
            log("presence updated: %s" % (payload if activity else "cleared"))

    def ensure_ipc(self, now):
        if self.ipc is not None and self.ipc.connected:
            return True

        if self.ipc is not None:
            self.ipc.close()
            self.ipc = None

        if now - self.last_connect_attempt < 10:
            return False
        self.last_connect_attempt = now

        try:
            self.ipc = DiscordIPC(self.config["client_id"]).connect()
        except DiscordIPCError as exc:
            log_throttled("connect", "Discord: %s" % exc, 60)
            return False

        log("connected to Discord (%s)" % self.ipc.path)
        self.last_payload = None
        self.last_reported_error = None
        return True

    def shutdown(self):
        self.state.save()
        if self.ipc is not None:
            try:
                if self.ipc.connected:
                    self.ipc.set_activity(None)
            except DiscordIPCError:
                pass
            self.ipc.close()
            self.ipc = None


# --------------------------------------------------------------------------- #
# single instance
# --------------------------------------------------------------------------- #
MUTEX_NAME = "Local\\GTA6RPC-single-instance"
STOP_EVENT_NAME = "Local\\GTA6RPC-stop"
ERROR_ALREADY_EXISTS = 183
SYNCHRONIZE = 0x00100000
EVENT_MODIFY_STATE = 0x0002

_instance_handle = None
_stop_event = None


def _kernel32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    ]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.OpenMutexW.restype = wintypes.HANDLE
    kernel32.CreateEventW.argtypes = [
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    ]
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.OpenEventW.restype = wintypes.HANDLE
    kernel32.SetEvent.argtypes = [wintypes.HANDLE]
    kernel32.SetEvent.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


def already_running():
    """True when another copy owns the single-instance mutex."""
    global _instance_handle
    if sys.platform != "win32":
        return False

    kernel32 = _kernel32()
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return False
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return True
    _instance_handle = handle
    return False


def instance_exists():
    """True when any copy of the app owns the single-instance mutex."""
    if sys.platform != "win32":
        return False
    kernel32 = _kernel32()
    handle = kernel32.OpenMutexW(SYNCHRONIZE, False, MUTEX_NAME)
    if not handle:
        return False
    kernel32.CloseHandle(handle)
    return True


def create_stop_event():
    """Event used by `--stop` so the installer can close a running copy."""
    global _stop_event
    if sys.platform != "win32":
        return
    _stop_event = _kernel32().CreateEventW(None, True, False, STOP_EVENT_NAME)


def stop_requested():
    if sys.platform != "win32" or not _stop_event:
        return False
    return _kernel32().WaitForSingleObject(_stop_event, 0) == 0


def request_stop(timeout=6.0):
    """Ask a running copy to quit; True when no copy is left running."""
    if sys.platform != "win32":
        return True
    if not instance_exists():
        return True

    kernel32 = _kernel32()
    event = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, STOP_EVENT_NAME)
    if event:
        kernel32.SetEvent(event)
        kernel32.CloseHandle(event)

    deadline = time.time() + timeout
    while time.time() < deadline:
        if not instance_exists():
            return True
        time.sleep(0.2)
    return not instance_exists()


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="%s — Discord Rich Presence for GTA VI" % APP_NAME,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python gta6_rpc.py --list-processes\n"
            "  python gta6_rpc.py --dry-run --once\n"
            "  python gta6_rpc.py\n"
        ),
    )
    parser.add_argument("--config", default=None, help="path to config.json")
    parser.add_argument(
        "--dry-run", action="store_true", help="print the payload without talking to Discord"
    )
    parser.add_argument("--once", action="store_true", help="run a single cycle and exit")
    parser.add_argument(
        "--stop", action="store_true", help="ask a running copy to quit and exit"
    )
    parser.add_argument(
        "--list-processes", action="store_true", help="list running executables and exit"
    )
    parser.add_argument("--verbose", action="store_true", help="verbose logging")
    parser.add_argument("--version", action="version", version="%(prog)s " + APP_VERSION)
    return parser.parse_args(argv)


def load_config(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8-sig") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError("the top level must be a JSON object")
    return deep_merge(DEFAULTS, raw)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError, AttributeError):
            pass

    args = parse_args(argv)

    global _log_path
    _log_path = expand(DEFAULTS["log_file"])

    if args.list_processes:
        names = sorted({name for name, _pid in snapshot_processes() if name})
        emit("\n".join(names))
        return 0

    if args.stop:
        stopped = request_stop()
        log("stop requested" if stopped else "no running instance to stop")
        return 0 if stopped else 1

    config_path = find_config(args.config)
    try:
        config = load_config(config_path)
    except (OSError, ValueError) as exc:
        return fatal(
            "config could not be read: %s\n\n%s\n\n"
            "Fix the file or delete it to generate a new template."
            % (config_path, exc)
        )

    if config is None:
        example = resource_path("config.example.json")
        if os.path.isfile(example):
            try:
                with open(example, encoding="utf-8-sig") as src, open(
                    config_path, "w", encoding="utf-8"
                ) as dst:
                    dst.write(src.read())
            except OSError:
                pass
        return fatal(
            "config not found: %s\n\n"
            "A template was created from config.example.json — set \"client_id\" "
            "and run again." % config_path
        )

    _log_path = expand(config.get("log_file") or "") or _log_path

    config["client_id"] = resolve_client_id(config)
    client_id = config["client_id"]
    if not args.dry_run and not (client_id and client_id.isdigit()):
        return fatal(
            "config: \"client_id\" must be the numeric Application ID from the "
            "Discord Developer Portal.\n\nFile: %s" % config_path
        )

    config["poll_seconds"] = max(1, int(config.get("poll_seconds") or 5))
    config["update_seconds"] = max(5, int(config.get("update_seconds") or 20))

    if not args.dry_run and not args.once:
        if already_running():
            log("another instance is already running; exiting")
            return 0

    app = PresenceApp(config, args)
    if args.verbose:
        log("config: %s" % config_path)
        log("processes: %s" % ", ".join(config["processes"]))
        log("launchers: %s" % ", ".join(
            "%s (%s)" % (entry.get("name"), ", ".join(entry.get("processes") or []))
            for entry in app.launchers()
        ))

    try:
        create_stop_event()
        while True:
            if stop_requested():
                log("stop requested; exiting")
                break
            app.tick()
            if args.once:
                break
            time.sleep(config["poll_seconds"])
    except KeyboardInterrupt:
        log("shutting down")
    finally:
        app.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
