"""Desktop context: what is going on right now, as seen by the assistant.

The benchmark uses simulated context dicts. A real provider (playerctl, hyprctl, ...)
implements the same shape: a flat dict of short facts.
"""

KEYS = {
    "music": "Echo Music app",            # "playing" | "paused" | absent
    "browser_video": "video in browser",  # "playing" | "paused" | absent
    "focused_window": "focused window",   # app name
    "on_call": "voice call",              # True | absent
}


def describe(ctx):
    """Render a context dict as short plain text for a prompt."""
    if not ctx:
        return "Nothing notable is happening (no media playing, no call)."
    parts = []
    for key, label in KEYS.items():
        if key not in ctx:
            continue
        val = ctx[key]
        if key == "on_call":
            parts.append("the user is on a voice call" if val else "")
        elif key == "focused_window":
            parts.append(f"focused window: {val}")
        else:
            parts.append(f"{label}: {val}")
    for key in ("music", "browser_video"):
        if key not in ctx:
            parts.append(f"{KEYS[key]}: nothing")
    return "; ".join(p for p in parts if p) + "."
