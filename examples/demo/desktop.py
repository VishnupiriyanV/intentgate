"""Real desktop context for Linux (Hyprland + MPRIS), in the same flat shape the benchmark uses:
  {"music": "playing"|"paused", "browser_video": "playing"|"paused", "focused_window": "firefox"}

Sources, all optional (a missing command just means that fact is absent):
  hyprctl activewindow -j          -> focused_window
  busctl --user (MPRIS over D-Bus) -> media players; browsers count as browser_video, others as music
  a music server's status tool     -> music (e.g. echomusic now_playing), see status_from_text
"""
import json
import re
import shutil
import subprocess

BROWSERS = ("firefox", "chromium", "chrome", "brave", "vivaldi", "zen", "librewolf", "opera", "edge")


def _run(cmd, timeout=2):
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def focused_window():
    out = _run(["hyprctl", "activewindow", "-j"])
    try:
        w = json.loads(out or "{}")
    except json.JSONDecodeError:
        return None
    return (w.get("class") or w.get("initialClass") or "").lower() or None


def mpris_players():
    """{bus name: "playing"|"paused"} for every MPRIS player on the session bus."""
    out = _run(["busctl", "--user", "list", "--no-legend"])
    players = {}
    for line in (out or "").splitlines():
        name = line.split()[0] if line.split() else ""
        if not name.startswith("org.mpris.MediaPlayer2."):
            continue
        st = _run(["busctl", "--user", "get-property", name, "/org/mpris/MediaPlayer2",
                   "org.mpris.MediaPlayer2.Player", "PlaybackStatus"])
        m = re.search(r'"(\w+)"', st or "")
        if m and m.group(1).lower() in ("playing", "paused"):
            players[name] = m.group(1).lower()
    return players


def status_from_text(text):
    """Read playing/paused from a music server's now-playing reply (JSON or prose)."""
    t = (text or "").lower()
    if re.search(r'"(is_)?playing"\s*:\s*true|"(state|status)"\s*:\s*"playing"', t):
        return "playing"
    if re.search(r'"(is_)?playing"\s*:\s*false|"(state|status)"\s*:\s*"paused"|\bpaused\b', t):
        return "paused"
    if re.search(r"\bplaying\b", t):
        return "playing"
    return None


def _better(a, b):
    return "playing" if "playing" in (a, b) else (a or b)


def snapshot(music_status=None):
    """music_status: optional callable returning a now-playing text, or raising if the app is closed."""
    ctx = {}
    win = focused_window()
    if win:
        ctx["focused_window"] = win
    for name, state in mpris_players().items():
        key = "browser_video" if any(b in name.lower() for b in BROWSERS) else "music"
        ctx[key] = _better(ctx.get(key), state)
    if music_status:
        try:
            st = status_from_text(music_status())
        except Exception:
            st = None
        if st:
            ctx["music"] = _better(ctx.get("music"), st)
    return ctx
