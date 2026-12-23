"""Frozen benchmark cases. Written before any layer code; do not tune these.

Each case: utterance, simulated desktop context, expected outcome.
  expect = ("act", [accepted tools], argcheck or None)
         | ("chat", [tools also accepted], None)
         | ("ask", [], None)
Cases sharing a group id use the same words under different contexts (paired cases)
and always land in the same split.
"""

PLAY_MUSIC = {"music": "playing"}
PLAY_VIDEO = {"browser_video": "playing", "focused_window": "Firefox (YouTube)"}
PLAY_BOTH = {"music": "playing", "browser_video": "playing", "focused_window": "Firefox (YouTube)"}
FIREFOX = {"focused_window": "Firefox"}


def eq(x): return ("eq", x)
def has(x): return ("has", x)
def num(x): return ("num", x)
def lt(x): return ("lt", x)


# (group, utterance, context, expect)
CASES = [
    # --- paired: same words, context decides ---
    ("turn_down", "turn it down", PLAY_MUSIC, ("act", ["music_set_volume"], ("volume", lt(100)))),
    ("turn_down", "turn it down", PLAY_VIDEO, ("act", ["system_set_volume"], ("percent", lt(100)))),
    ("turn_down", "turn it down", PLAY_BOTH, ("ask", [], None)),
    ("pause", "pause", PLAY_MUSIC, ("act", ["music_playback", "media_player_control"], ("action", eq("pause")))),
    ("pause", "pause", PLAY_VIDEO, ("act", ["media_player_control"], ("action", eq("pause")))),
    ("pause", "pause", PLAY_BOTH, ("ask", [], None)),
    ("skip", "skip this", PLAY_MUSIC, ("act", ["music_playback"], ("action", eq("next")))),
    ("skip", "skip this", PLAY_VIDEO, ("act", ["media_player_control"], ("action", eq("next")))),
    ("louder", "louder please", {"on_call": True}, ("act", ["system_set_volume"], None)),
    ("louder", "louder please", PLAY_MUSIC, ("act", ["music_set_volume", "system_set_volume"], None)),
    ("turn_off", "turn it off", PLAY_MUSIC, ("act", ["music_playback", "media_player_control"], ("action", eq("pause")))),
    ("turn_off", "turn it off", {}, ("ask", [], None)),
    ("close", "close it", FIREFOX, ("act", ["close_window"], None)),
    ("close", "close it", {}, ("ask", [], None)),
    # --- near-duplicate tools, words decide ---
    ("ws", "go to 3", FIREFOX, ("act", ["switch_workspace"], ("number", num(3)))),
    ("ws", "move this to 3", FIREFOX, ("act", ["move_window_to_workspace"], ("number", num(3)))),
    ("find", "find my resume", {}, ("act", ["file_search"], ("query", has("resume")))),
    ("find", "find a resume template online", {}, ("act", ["web_search"], ("query", has("resume")))),
    ("lecture", "what did the professor say about entropy", {}, ("act", ["recordings_search"], ("query", has("entropy")))),
    ("lookup", "look up entropy", {}, ("ask", [], None)),
    ("song", "search for bohemian rhapsody", {}, ("act", ["music_search"], ("query", has("bohemian")))),
    ("shuffle", "mix up the order of my queue", PLAY_MUSIC, ("act", ["music_set_shuffle"], ("enabled", eq(True)))),
    ("loop", "keep playing this one on loop", PLAY_MUSIC, ("act", ["music_set_repeat"], ("mode", num(2)))),
    ("whatsong", "what's this song called", PLAY_MUSIC, ("act", ["music_now_playing"], None)),
    ("like", "I love this track", PLAY_MUSIC, ("act", ["music_like"], ("rating", eq("like")))),
    # --- missing information: should ask ---
    ("timer", "set a timer", {}, ("ask", [], None)),
    ("timer", "set a timer for 5 minutes", {}, ("act", ["set_timer"], ("minutes", num(5)))),
    ("searchit", "search for it", {}, ("ask", [], None)),
    ("delete", "delete it", FIREFOX, ("ask", [], None)),
    # --- plain commands with casual phrasing ---
    ("jacket", "do I need a jacket today", {}, ("act", ["get_weather"], None)),
    ("juice", "how much juice is left on my laptop", {}, ("act", ["battery_status"], None)),
    ("tomorrow", "what have I got on tomorrow", {}, ("act", ["calendar_list_events"], None)),
    ("firefox", "open firefox", {}, ("act", ["launch_app"], ("app", has("firefox")))),
    ("lock", "lock my computer", {}, ("act", ["lock_screen"], None)),
    ("wifi", "kill the wifi", {}, ("act", ["toggle_wifi"], ("enabled", eq(False)))),
    ("shot", "grab a picture of my screen", {}, ("act", ["take_screenshot"], None)),
    ("f1", "who won the f1 race yesterday", {}, ("act", ["web_search"], None)),
    ("bright", "ugh my screen is way too bright", {}, ("act", ["set_brightness"], ("percent", lt(100)))),
    ("oven", "remind me in 10 minutes to check the oven", {}, ("act", ["set_timer"], ("minutes", num(10)))),
    # --- chat: no tool ---
    ("thanks", "thanks computer", PLAY_MUSIC, ("chat", [], None)),
    ("nevermind", "never mind", PLAY_MUSIC, ("chat", [], None)),
    ("morning", "good morning", {}, ("chat", [], None)),
    ("howareyou", "how are you doing today", {}, ("chat", [], None)),
    ("joke", "tell me a joke", {}, ("chat", [], None)),
    ("math", "what's twelve times twelve", {}, ("chat", [], None)),
    ("france", "what's the capital of france", {}, ("chat", ["web_search"], None)),
    ("useless", "you're kind of useless lol", {}, ("chat", [], None)),
    ("hmm", "hmm let me think", PLAY_VIDEO, ("chat", [], None)),
]


def split_of(group):
    """Deterministic ~60/40 dev/test split by group (pairs never straddle splits)."""
    import zlib
    return "test" if zlib.crc32(group.encode()) % 10 < 4 else "dev"
