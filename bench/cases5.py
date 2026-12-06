"""Frozen cases for fix 4 (over-asking: the model asks about a detail that has a safe default).
Written 2026-12-06 before the fix-4 code. Do not tune these.

Acts: every required detail is said, inferable, or has a safe default (here, today, whole screen).
Asks: controls that must still ask, either a vague referent with nothing in context, or a must-say detail.
"""
from cases import PLAY_MUSIC, FIREFOX, eq, has, num  # noqa: F401

ASK = ("ask", [], None)

CASES5 = [
    ("o_rain", "is it going to rain", {}, ("act", ["get_weather"], None)),
    ("o_today", "what do I have today", {}, ("act", ["calendar_list_events"], None)),
    ("o_snap", "take a screen grab", {}, ("act", ["take_screenshot"], None)),
    ("o_cold", "how cold is it outside", {}, ("act", ["get_weather"], None)),
    ("o_meetings", "any meetings coming up", {}, ("act", ["calendar_list_events"], None)),
    ("o_clip", "what's on my clipboard", {}, ("act", ["read_clipboard"], None)),
    ("o_charge", "how much charge is left", {}, ("act", ["battery_status"], None)),
    ("o_song", "what song is this", PLAY_MUSIC, ("act", ["music_now_playing"], None)),
    ("o_upnext", "what's coming up in the queue", PLAY_MUSIC, ("act", ["music_queue_list"], None)),
    ("o_similar", "play more like this", PLAY_MUSIC, ("act", ["music_start_radio"], None)),
    ("o_sources", "which recordings do I have", {}, ("act", ["recordings_list_sources"], None)),
    ("o_indexing", "is my recordings index up to date", {}, ("act", ["recordings_index_status"], None)),
    ("o_lockit", "lock my computer", {}, ("act", ["lock_screen"], None)),
    ("o_closefx", "close this window", FIREFOX, ("act", ["close_window"], None)),
    # must still ask
    ("o_shutit", "shut it off", {}, ASK),
    ("o_getrid", "get rid of that", {}, ASK),
    ("o_change", "change it", {}, ASK),
    ("o_alarm", "set a countdown", {}, ASK),
    ("o_goto", "take me to a website", {}, ASK),
    ("o_openapp", "open a program for me", {}, ASK),
    ("o_lookfor", "look something up online", {}, ASK),
    ("o_jump", "switch to a different workspace", FIREFOX, ASK),
]

# Alternate cases between dev and test (11/11), fixed before any results.
SPLIT5 = {g: ("dev" if i % 2 == 0 else "test") for i, (g, *_rest) in enumerate(CASES5)}
