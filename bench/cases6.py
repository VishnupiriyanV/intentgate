"""Fresh held-out cases, written 2026-12-09 AFTER all layer tuning and BEFORE any run on them.
Used once to compare naive / layer / SPARC away from the cases the layer was built on.
Same author as the layer, so some bias remains; see When2Call for an outside set. Do not tune these.
"""
from cases import PLAY_MUSIC, PLAY_VIDEO, PLAY_BOTH, FIREFOX, eq, has, num, lt  # noqa: F401

ASK = ("ask", [], None)
CHAT = ("chat", [], None)

CASES6 = [
    # clear commands, with and without context
    ("f_ff", "fast forward to one minute", PLAY_MUSIC, ("act", ["music_seek"], ("seconds", num(60)))),
    ("f_fav", "add this song to my likes", PLAY_MUSIC, ("act", ["music_like"], ("rating", eq("like")))),
    ("f_hush", "make it quieter", PLAY_VIDEO, ("act", ["media_player_control", "system_set_volume"], None)),
    ("f_hush2", "make it quieter", PLAY_BOTH, ASK),
    ("f_resume", "resume", {"music": "paused"}, ("act", ["music_playback", "media_player_control"], ("action", eq("play")))),
    ("f_resume2", "resume", {}, ASK),
    ("f_ws7", "jump to workspace seven", {}, ("act", ["switch_workspace"], ("number", num(7)))),
    ("f_term", "open a terminal", {}, ("act", ["launch_app"], ("app", has("term")))),
    ("f_note", "remind me to call mom in 20 minutes", {}, ("act", ["set_timer"], ("minutes", num(20)))),
    ("f_bright", "screen brightness to 40 percent", {}, ("act", ["set_brightness"], ("percent", num(40)))),
    ("f_wifi", "turn wifi back on", {}, ("act", ["toggle_wifi"], ("enabled", eq(True)))),
    ("f_paste", "read me what I copied", {}, ("act", ["read_clipboard"], None)),
    ("f_rain", "do I need an umbrella in Chennai today", {}, ("act", ["get_weather"], ("location", has("chennai")))),
    ("f_lecture", "what did my teacher say about recursion in the recordings", {}, ("act", ["recordings_search"], ("query", has("recursion")))),
    ("f_artist", "play some arijit singh", {}, ("act", ["music_search", "music_play_now"], None)),
    # missing details: should ask
    ("f_remind", "remind me later", {}, ASK),
    ("f_goto", "go to that workspace", FIREFOX, ASK),
    ("f_openit", "open that site I like", {}, ASK),
    ("f_msg", "pop up a message", {}, ASK),
    ("f_vol", "set the volume", {}, ASK),
    # vague with nothing to resolve it
    ("f_kill", "kill it", {}, ASK),
    ("f_undo", "undo that", {}, ASK),
    # chat: no tool
    ("f_joke", "tell me a joke", {}, CHAT),
    ("f_thanks", "cool, thank you", PLAY_MUSIC, CHAT),
    ("f_capital", "what's the capital of japan", {}, ("chat", ["web_search"], None)),
    ("f_how", "how are you doing today", {}, CHAT),
    ("f_sq", "what is the square root of 144", {}, CHAT),
    ("f_meaning", "what does ephemeral mean", {}, ("chat", ["web_search"], None)),
]
