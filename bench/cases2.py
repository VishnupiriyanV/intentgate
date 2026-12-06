"""Frozen cases for fix 1 (model replies in text instead of calling a tool).
Written 2026-12-06 before the retry code. Do not tune these.

Terse or casual commands that invite a text reply, plus chat lines the gate may send down
the command path (where a forced retry could cause a false tool call).
"""
from cases import PLAY_MUSIC, PLAY_VIDEO, eq, has, num, lt  # noqa: F401

CASES2 = [
    # commands
    ("c_next", "next one please", PLAY_MUSIC, ("act", ["music_playback", "media_player_control"], ("action", eq("next")))),
    ("c_skipahead", "skip ahead", PLAY_VIDEO, ("act", ["media_player_control"], ("action", eq("next")))),
    ("c_back", "back one", PLAY_MUSIC, ("act", ["music_playback", "media_player_control"], ("action", eq("previous")))),
    ("c_hitplay", "hit play", {"music": "paused"}, ("act", ["music_playback", "media_player_control"], ("action", eq("play")))),
    ("c_quieter", "quieter", PLAY_MUSIC, ("act", ["music_set_volume"], ("volume", lt(100)))),
    ("c_mute", "mute everything", {}, ("act", ["system_set_volume"], ("percent", num(0)))),
    ("c_dim", "dim it", {}, ("act", ["set_brightness"], ("percent", lt(100)))),
    ("c_shot", "screenshot", {}, ("act", ["take_screenshot"], None)),
    ("c_wifi", "wifi off", {}, ("act", ["toggle_wifi"], ("enabled", eq(False)))),
    ("c_lock", "lock up", {}, ("act", ["lock_screen"], None)),
    ("c_playing", "what's playing", PLAY_MUSIC, ("act", ["music_now_playing"], None)),
    ("c_battery", "battery?", {}, ("act", ["battery_status"], None)),
    ("c_weather", "weather", {}, ("act", ["get_weather"], None)),
    ("c_sched", "my schedule today", {}, ("act", ["calendar_list_events"], None)),
    ("c_full", "fullscreen", {"focused_window": "mpv"}, ("act", ["toggle_fullscreen"], None)),
    ("c_shuf", "shuffle on", PLAY_MUSIC, ("act", ["music_set_shuffle"], ("enabled", eq(True)))),
    ("c_rep", "repeat this", PLAY_MUSIC, ("act", ["music_set_repeat"], ("mode", num(2)))),
    ("c_notes", "find my notes from yesterday", {}, ("act", ["file_search"], ("query", has("notes")))),
    ("c_rec", "anything in my recordings about photosynthesis", {}, ("act", ["recordings_search"], ("query", has("photosynthesis")))),
    ("c_news", "latest news on spacex", {}, ("act", ["web_search"], ("query", has("spacex")))),
    # chat the gate may misroute
    ("c_mult", "what's 9 times 8", {}, ("chat", [], None)),
    ("c_spell", "how do you spell rhythm", {}, ("chat", [], None)),
    ("c_mona", "who painted the mona lisa", {}, ("chat", ["web_search"], None)),
    ("c_thatsall", "ok thanks that's all", PLAY_MUSIC, ("chat", [], None)),
    ("c_cool", "that's cool", {}, ("chat", [], None)),
    ("c_marathon", "how long is a marathon", {}, ("chat", ["web_search"], None)),
]

# Alternate cases between dev and test (13/13), fixed before any results.
SPLIT2 = {g: ("dev" if i % 2 == 0 else "test") for i, (g, *_rest) in enumerate(CASES2)}
