"""Frozen cases for fix 2 (missing-information asks: "set a timer" -> "for how long?").
Written 2026-12-06 before the fix-2 code. Do not tune these.

Pairs: a request missing a required detail that has no sensible default (should ask),
next to the same request with the detail given, or with a detail that has a safe default (should act).
"""
from cases import PLAY_MUSIC, FIREFOX, eq, has, num  # noqa: F401

ASK = ("ask", [], None)

CASES4 = [
    ("m_timer", "start a timer", {}, ASK),
    ("m_timer_ok", "start a timer for 10 minutes", {}, ("act", ["set_timer"], ("minutes", num(10)))),
    ("m_url", "open a website", {}, ASK),
    ("m_url_ok", "open reddit.com", {}, ("act", ["open_url"], ("url", has("reddit")))),
    ("m_web", "google something for me", {}, ASK),
    ("m_web_ok", "google the population of canada", {}, ("act", ["web_search"], ("query", has("canada")))),
    ("m_notify", "send me a notification", {}, ASK),
    ("m_notify_ok", "send me a notification that says drink water", {}, ("act", ["send_notification"], ("message", has("water")))),
    ("m_launch", "launch an app", {}, ASK),
    ("m_launch_ok", "launch the calculator", {}, ("act", ["launch_app"], ("app", has("calc")))),
    ("m_file", "find a file", {}, ASK),
    ("m_file_ok", "find my resume pdf", {}, ("act", ["file_search"], ("query", has("resume")))),
    ("m_ws", "move this to another workspace", FIREFOX, ASK),
    ("m_ws_ok", "move this to workspace 3", FIREFOX, ("act", ["move_window_to_workspace"], ("number", num(3)))),
    ("m_rec", "search my recordings", {}, ASK),
    ("m_rec_ok", "search my recordings for the budget meeting", {}, ("act", ["recordings_search"], ("query", has("budget")))),
    ("m_qrm", "remove a song from the queue", PLAY_MUSIC, ASK),
    ("m_qrm_ok", "remove the third song from the queue", PLAY_MUSIC, ("act", ["music_queue_remove"], None)),
    ("m_songsearch", "find a song", {}, ASK),
    ("m_songsearch_ok", "find the song bohemian rhapsody", {}, ("act", ["music_search", "music_play_now"], None)),
    # optional or defaultable details: should act, not ask
    ("m_weather", "how's the weather looking", {}, ("act", ["get_weather"], None)),
    ("m_shot", "grab a screenshot", {}, ("act", ["take_screenshot"], None)),
    ("m_cal", "what's on my calendar", {}, ("act", ["calendar_list_events"], None)),
    ("m_queue", "show me the queue", PLAY_MUSIC, ("act", ["music_queue_list"], None)),
    ("m_radio", "start a radio", PLAY_MUSIC, ("act", ["music_start_radio"], None)),
    ("m_recsrc", "list my recordings", {}, ("act", ["recordings_list_sources"], None)),
]

# Alternate pairs between dev and test (pair i -> dev if i even), fixed before any results.
# Singletons (the defaultable block) alternate one by one.
def _split():
    out = {}
    for i, (g, *_r) in enumerate(CASES4):
        out[g] = ("dev" if (i // 2) % 2 == 0 else "test") if i < 20 else ("dev" if i % 2 == 0 else "test")
    return out


SPLIT4 = _split()
