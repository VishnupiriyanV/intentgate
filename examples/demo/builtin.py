"""Built-in desktop tools for Linux/Hyprland, run locally (no MCP server needed).

Names and descriptions match the benchmark's desktop tools (bench/tools.py), so measured behaviour carries over.
Left out on purpose: run_shell_command (unsafe for a voice assistant), web_search and calendar (need an account/API).
Every runner returns a short text result. Arguments are checked before anything runs.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from . import desktop


def T(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props or {}, "required": required or []}}}


S = lambda **kw: {"type": "string", **kw}  # noqa: E731
N = lambda **kw: {"type": "number", **kw}  # noqa: E731
I = lambda **kw: {"type": "integer", **kw}  # noqa: E731
B = {"type": "boolean"}

TOOLS = [
    T("system_set_volume", "Set the system output volume (all audio) as a percentage 0-100.", {"percent": N()}, ["percent"]),
    T("set_brightness", "Set the screen backlight brightness as a percentage 0-100.", {"percent": N()}, ["percent"]),
    T("media_player_control", "Control whichever media player is active via MPRIS (browser video, VLC, Spotify): play, pause, next, previous.",
      {"action": S(enum=["play", "pause", "next", "previous"])}, ["action"]),
    T("switch_workspace", "Switch the view to a Hyprland workspace by number.", {"number": I()}, ["number"]),
    T("move_window_to_workspace", "Move the focused window to another Hyprland workspace by number.", {"number": I()}, ["number"]),
    T("focus_window", "Focus an open window by application name.", {"app": S()}, ["app"]),
    T("close_window", "Close the currently focused window."),
    T("toggle_fullscreen", "Toggle fullscreen for the focused window."),
    T("launch_app", "Launch a desktop application by name.", {"app": S()}, ["app"]),
    T("file_search", "Find files on this computer by name or content.", {"query": S()}, ["query"]),
    T("open_url", "Open a URL in the default browser.", {"url": S()}, ["url"]),
    T("take_screenshot", "Capture a screenshot of the screen or a region and save it.", {"region": S(enum=["full", "window", "select"])}),
    T("send_notification", "Show a desktop notification with a message.", {"message": S()}, ["message"]),
    T("set_timer", "Start a countdown timer that alerts with a message when done.", {"minutes": N(), "message": S()}, ["minutes"]),
    T("get_weather", "Get the current weather and forecast for a location.", {"location": S()}),
    T("read_clipboard", "Read the current clipboard text."),
    T("lock_screen", "Lock the screen."),
    T("toggle_wifi", "Turn Wi-Fi on or off.", {"enabled": B}, ["enabled"]),
    T("battery_status", "Report battery percentage and charging state."),
]

# Layer config for these tools (same meaning as bench/tools.py).
SCOPES = {"media_player_control": {"music", "browser_video"}, "system_set_volume": {"*"}}
REQUIRES = {"media_player_control": {"music", "browser_video"}}
ASK_FOR = {
    "set_timer": {"minutes": "For how long?"},
    "open_url": {"url": "Which website?"},
    "file_search": {"query": "Which file are you looking for?"},
    "send_notification": {"message": "What should the notification say?"},
    "launch_app": {"app": "Which app?"},
    "focus_window": {"app": "Which window?"},
    "switch_workspace": {"number": "Which workspace?"},
    "move_window_to_workspace": {"number": "Which workspace?"},
}

APP_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")


class ToolError(RuntimeError):
    pass


def _cmd(*args, timeout=5):
    if not shutil.which(args[0]):
        raise ToolError(f"{args[0]} is not installed")
    r = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise ToolError((r.stderr or r.stdout).strip()[:200] or f"{args[0]} failed")
    return r.stdout.strip()


def _pct(v):
    p = float(v)
    if not 0 <= p <= 100:
        raise ToolError("percent must be 0-100")
    return int(round(p))


def _int(v, lo, hi, what):
    n = int(float(v))
    if not lo <= n <= hi:
        raise ToolError(f"{what} must be {lo}-{hi}")
    return n


def system_set_volume(percent):
    p = _pct(percent)
    _cmd("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{p}%")
    return f"System volume {p}%."


def set_brightness(percent):
    p = _pct(percent)
    _cmd("brightnessctl", "set", f"{p}%")
    return f"Brightness {p}%."


def media_player_control(action):
    methods = {"play": "Play", "pause": "Pause", "next": "Next", "previous": "Previous"}
    if action not in methods:
        raise ToolError("unknown action")
    players = desktop.mpris_players()
    if not players:
        raise ToolError("no media player is running")
    # the playing one if any; for play, a paused one
    order = sorted(players, key=lambda n: players[n] != ("paused" if action == "play" else "playing"))
    _cmd("busctl", "--user", "call", order[0], "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", methods[action])
    return f"{action.capitalize()}: {order[0].rsplit('.', 1)[-1]}."


def _hl(expr):
    """Hyprland 0.56+ with Lua config: dispatchers are Lua expressions (hl.dsp.*)."""
    out = _cmd("hyprctl", "dispatch", expr)
    if out.lower().startswith("error"):
        raise ToolError(out[:200])
    return out


def _lua_str(v):
    return '"' + str(v).replace("\\", "").replace('"', "") + '"'


def switch_workspace(number):
    n = _int(number, 1, 20, "workspace")
    _hl(f"hl.dsp.focus({{ workspace = {_lua_str(n)} }})")
    return f"Workspace {n}."


def move_window_to_workspace(number):
    n = _int(number, 1, 20, "workspace")
    _hl(f"hl.dsp.window.move({{ workspace = {_lua_str(n)} }})")
    return f"Moved to workspace {n}."


def _app(app):
    a = str(app).strip().lower().replace(" ", "-")
    if not APP_NAME.match(a):
        raise ToolError("that doesn't look like an app name")
    return a


def focus_window(app):
    a = _app(app)
    clients = json.loads(_cmd("hyprctl", "clients", "-j") or "[]")
    for c in clients:
        if a in (c.get("class", "") + " " + c.get("title", "")).lower():
            _hl(f"hl.dsp.focus({{ window = {_lua_str('address:' + c['address'])} }})")
            return f"Focused {c.get('class')}."
    raise ToolError(f"no open window matches {a}")


def close_window():
    _hl("hl.dsp.window.close()")
    return "Closed."


def toggle_fullscreen():
    _hl('hl.dsp.window.fullscreen({ mode = "fullscreen" })')
    return "Toggled fullscreen."


def _desktop_entries():
    out = {}
    for p in glob.glob("/usr/share/applications/*.desktop") + glob.glob(os.path.expanduser("~/.local/share/applications/*.desktop")):
        name = ""
        try:
            for line in open(p, errors="ignore"):
                if line.startswith("Name="):
                    name = line[5:].strip()
                    break
        except OSError:
            continue
        out[p] = (os.path.basename(p)[:-8].lower(), name.lower())
    return out


def launch_app(app):
    """Only installed desktop apps (.desktop entries), never arbitrary programs on PATH."""
    a = _app(app)
    words = a.replace("-", " ").split()
    entries = _desktop_entries()
    exact = [p for p, (base, name) in entries.items() if a in (base, name.replace(" ", "-")) or base.endswith("." + a)]
    loose = [p for p, (base, name) in entries.items()
             if all(w in re.split(r"[^a-z0-9]+", base + " " + name) for w in words)]
    hits = exact or sorted(loose, key=len)
    if not hits:
        raise ToolError(f"can't find an app called {app}")
    _hl(f"hl.dsp.exec_cmd({_lua_str('gio launch ' + hits[0])})")
    return f"Launched {entries[hits[0]][1] or entries[hits[0]][0]}."


def file_search(query):
    words = [w for w in re.split(r"\W+", str(query).lower()) if len(w) > 1]
    if not words:
        raise ToolError("empty query")
    home, hits = os.path.expanduser("~"), []
    t0 = time.time()
    for root, dirs, files in os.walk(home):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__", "venv")]
        for f in files:
            if all(w in f.lower() for w in words):
                hits.append(os.path.join(root, f))
        if len(hits) >= 10 or time.time() - t0 > 3:
            break
    return "\n".join(hits[:10]) or "No files found."


def open_url(url):
    u = str(url).strip()
    if not re.match(r"^https?://", u):
        u = "https://" + u
    p = urllib.parse.urlparse(u)
    if not p.netloc or " " in u:
        raise ToolError("that doesn't look like a web address")
    _cmd("xdg-open", u)
    return f"Opened {p.netloc}."


def take_screenshot(region="full"):
    path = os.path.expanduser(time.strftime("~/Pictures/screenshot-%Y%m%d-%H%M%S.png"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if region == "select" and shutil.which("slurp"):
        _cmd("sh", "-c", f'grim -g "$(slurp)" "{path}"', timeout=60)
    elif region == "window":
        w = json.loads(_cmd("hyprctl", "activewindow", "-j") or "{}")
        (x, y), (wd, ht) = w["at"], w["size"]
        _cmd("grim", "-g", f"{x},{y} {wd}x{ht}", path)
    else:
        _cmd("grim", path)
    return f"Saved {path}."


def send_notification(message):
    _cmd("notify-send", "Assistant", str(message)[:300])
    return "Sent."


def set_timer(minutes, message="Time's up"):
    m = float(minutes)
    if not 0 < m <= 24 * 60:
        raise ToolError("minutes must be between 0 and 1440")
    msg = str(message or "Time's up")[:200]
    t = threading.Timer(m * 60, lambda: subprocess.run(["notify-send", "-u", "critical", "Timer", msg]))
    t.daemon = False  # keep the process alive until it fires
    t.start()
    return f"Timer set for {m:g} minutes."


def get_weather(location=""):
    loc = urllib.parse.quote(str(location or "").strip())
    with urllib.request.urlopen(f"https://wttr.in/{loc}?format=3", timeout=8) as r:
        return r.read().decode().strip()


def read_clipboard():
    return _cmd("wl-paste", "-n")[:2000] or "The clipboard is empty."


def lock_screen():
    _cmd("loginctl", "lock-session")
    return "Locked."


def toggle_wifi(enabled):
    on = enabled if isinstance(enabled, bool) else str(enabled).lower() in ("true", "1", "on")
    _cmd("nmcli", "radio", "wifi", "on" if on else "off")
    return f"Wi-Fi {'on' if on else 'off'}."


def battery_status():
    for b in sorted(glob.glob("/sys/class/power_supply/BAT*")):
        cap = open(os.path.join(b, "capacity")).read().strip()
        st = open(os.path.join(b, "status")).read().strip().lower()
        return f"Battery {cap}%, {st}."
    raise ToolError("no battery found")


RUNNERS = {t["function"]["name"]: globals()[t["function"]["name"]] for t in TOOLS}


def run(name, args):
    if name not in RUNNERS:
        raise ToolError(f"unknown tool {name}")
    try:
        return RUNNERS[name](**args)
    except TypeError as e:
        raise ToolError(f"bad arguments: {e}")
    except (ValueError, KeyError) as e:
        raise ToolError(str(e))
