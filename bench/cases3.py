"""Frozen cases for fix 3 (model picks a wrong tool that doesn't match the words).
Written 2026-12-06 before the fix-3 code. Do not tune these.
"""
from cases import PLAY_MUSIC, FIREFOX, eq, has, num  # noqa: F401

CASES3 = [
    ("d_nextsong", "next song", PLAY_MUSIC, ("act", ["music_playback", "media_player_control"], ("action", eq("next")))),
    ("d_playnext", "play the next one", PLAY_MUSIC, ("act", ["music_playback", "media_player_control"], ("action", eq("next")))),
    ("d_movefx", "move firefox to 4", FIREFOX, ("act", ["move_window_to_workspace"], ("number", num(4)))),
    ("d_switch2", "switch over to 2", FIREFOX, ("act", ["switch_workspace"], ("number", num(2)))),
    ("d_random", "randomize the queue", PLAY_MUSIC, ("act", ["music_set_shuffle"], ("enabled", eq(True)))),
    ("d_shufoff", "shuffle off", PLAY_MUSIC, ("act", ["music_set_shuffle"], ("enabled", eq(False)))),
    ("d_loopall", "loop the whole playlist", PLAY_MUSIC, ("act", ["music_set_repeat"], ("mode", num(1)))),
    ("d_norepeat", "stop repeating", PLAY_MUSIC, ("act", ["music_set_repeat"], ("mode", num(0)))),
    ("d_restart", "go back to the start of the song", PLAY_MUSIC, ("act", ["music_seek"], ("seconds", num(0)))),
    ("d_2min", "skip to 2 minutes in", PLAY_MUSIC, ("act", ["music_seek"], ("seconds", num(120)))),
    ("d_clearq", "clear my queue", PLAY_MUSIC, ("act", ["music_queue_clear"], None)),
    ("d_brdown", "brightness down", {}, ("act", ["set_brightness"], None)),
    ("d_vol30", "volume to 30", PLAY_MUSIC, ("act", ["music_set_volume", "system_set_volume"], None)),
    ("d_radio", "start a radio from this", PLAY_MUSIC, ("act", ["music_start_radio"], None)),
    ("d_thumbs", "thumbs down", PLAY_MUSIC, ("act", ["music_like"], ("rating", eq("dislike")))),
    ("d_after", "what's after this song", PLAY_MUSIC, ("act", ["music_queue_list"], None)),
    ("d_indexed", "is the indexing finished", {}, ("act", ["recordings_index_status"], None)),
    ("d_myrec", "show my recordings", {}, ("act", ["recordings_list_sources"], None)),
    ("d_max", "maximize this", {"focused_window": "mpv"}, ("act", ["toggle_fullscreen"], None)),
    ("d_tofx", "switch to firefox", {}, ("act", ["focus_window"], ("app", has("firefox")))),
    ("d_startfx", "start firefox", {}, ("act", ["launch_app"], ("app", has("firefox")))),
    ("d_copied", "what did I just copy", {}, ("act", ["read_clipboard"], None)),
    ("d_notify", "pop up a note saying stretch", {}, ("act", ["send_notification"], ("message", has("stretch")))),
    ("d_yt", "open youtube.com", {}, ("act", ["open_url"], ("url", has("youtube")))),
]

# Alternate cases between dev and test (12/12), fixed before any results.
SPLIT3 = {g: ("dev" if i % 2 == 0 else "test") for i, (g, *_rest) in enumerate(CASES3)}
