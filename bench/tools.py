"""Benchmark tool set: 19 real MCP schemas (echomusic, whensaid; descriptions verbatim)
+ 21 synthetic desktop tools with deliberate near-duplicates."""

def T(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props or {}, "required": required or []}}}

S = lambda **kw: {"type": "string", **kw}
N = lambda **kw: {"type": "number", **kw}
I = lambda **kw: {"type": "integer", **kw}
B = {"type": "boolean"}
VID = S(pattern="^[A-Za-z0-9_-]{11}$")

# --- Real schemas: echomusic + whensaid MCP servers (descriptions copied verbatim) ---
TOOLS = [
 T("music_like", "Set a track rating to like, dislike or none. Check the track rating in now_playing or queue_list before writing. Defaults to the current track. Requires sign-in.", {"rating": S(enum=["like","dislike","none"]), "video_id": VID}, ["rating"]),
 T("music_now_playing", "Read the current track and playback state. The track ID is empty when no track is loaded."),
 T("music_play_now", "Use one video_id to insert a track next and start it, or one collection_id to replace the queue with an album, playlist, or artist tracks. Shuffle is available for collections and defaults to false.", {"video_id": VID, "collection_id": S(), "shuffle": B}),
 T("music_playback", "Play, pause, toggle playback, or go to the next or previous track. Returns the playback state.", {"action": S(enum=["play","pause","toggle","next","previous"])}, ["action"]),
 T("music_queue_add", "Add tracks in the given order. Use next to insert after the current track or end to append before upcoming recommendations. Adding to an empty queue starts playback.", {"video_ids": {"type":"array","items":VID}, "position": S(enum=["next","end"])}, ["video_ids","position"]),
 T("music_queue_clear", "Remove upcoming tracks and keep the current and played tracks. Requires confirm: true and an explicit request from the user.", {"confirm": B}, ["confirm"]),
 T("music_queue_list", "Read the queue in playback order, including recommendations. recommendations_start is the zero-based start of the recommendation section, or -1 when absent. Offset defaults to 0 and limit to 20.", {"limit": I(), "offset": I()}),
 T("music_queue_move", "Move an entry to its final queue index. Read the queue again before another move.", {"index": I(), "to": I()}, ["index","to"]),
 T("music_queue_remove", "Remove one entry by its queue index. The current track cannot be removed. Read the queue again before removing another entry.", {"index": I()}, ["index"]),
 T("music_search", "Search YouTube Music for songs (default), videos, albums, playlists, artists, or all. Use video_id to play or queue tracks. Pass collection_id to play_now to play a collection.", {"query": S(), "kind": S(enum=["songs","videos","albums","playlists","artists","all"])}, ["query"]),
 T("music_seek", "Seek to an absolute position in seconds in the current track. Start playback first.", {"seconds": N()}, ["seconds"]),
 T("music_set_repeat", "Set repeat to 0 (off), 1 (queue) or 2 (current track).", {"mode": I(enum=[0,1,2])}, ["mode"]),
 T("music_set_shuffle", "Enable or disable shuffle for the main queue. The recommendation section keeps its order.", {"enabled": B}, ["enabled"]),
 T("music_set_volume", "Set Echo Music's volume from 0 to 100 and save it for the next launch.", {"volume": N()}, ["volume"]),
 T("music_start_radio", "Replace the queue and start a radio from a track. Defaults to the current track.", {"video_id": VID}),
 T("recordings_get_transcript", "Read the transcript of one indexed file, optionally just a time range.", {"file": S(), "start": N(), "end": N()}, ["file"]),
 T("recordings_index_status", "Say whether indexing is running and how many files are done, waiting or failed."),
 T("recordings_list_sources", "List the recordings in the index with their length and status.", {"limit": I()}),
 T("recordings_search", "Find passages in the indexed recordings that match a query, best first. Mixes keyword and meaning-based matching, so paraphrases work.", {"query": S()}, ["query"]),
# --- Synthetic desktop tools, with deliberate near-duplicates ---
 T("system_set_volume", "Set the system output volume (all audio) as a percentage 0-100.", {"percent": N()}, ["percent"]),
 T("set_brightness", "Set the screen backlight brightness as a percentage 0-100.", {"percent": N()}, ["percent"]),
 T("media_player_control", "Control whichever media player is active via MPRIS (browser video, VLC, Spotify): play, pause, next, previous.", {"action": S(enum=["play","pause","next","previous"])}, ["action"]),
 T("switch_workspace", "Switch the view to a Hyprland workspace by number.", {"number": I()}, ["number"]),
 T("move_window_to_workspace", "Move the focused window to another Hyprland workspace by number.", {"number": I()}, ["number"]),
 T("focus_window", "Focus an open window by application name.", {"app": S()}, ["app"]),
 T("close_window", "Close the currently focused window."),
 T("toggle_fullscreen", "Toggle fullscreen for the focused window."),
 T("launch_app", "Launch a desktop application by name.", {"app": S()}, ["app"]),
 T("web_search", "Search the internet and return result titles and snippets.", {"query": S()}, ["query"]),
 T("file_search", "Find files on this computer by name or content.", {"query": S()}, ["query"]),
 T("open_url", "Open a URL in the default browser.", {"url": S()}, ["url"]),
 T("take_screenshot", "Capture a screenshot of the screen or a region and save it.", {"region": S(enum=["full","window","select"])}),
 T("send_notification", "Show a desktop notification with a message.", {"message": S()}, ["message"]),
 T("set_timer", "Start a countdown timer that alerts with a message when done.", {"minutes": N(), "message": S()}, ["minutes"]),
 T("get_weather", "Get the current weather and forecast for a location.", {"location": S()}),
 T("calendar_list_events", "List calendar events for a given day.", {"date": S(description="YYYY-MM-DD or 'today'/'tomorrow'")}, ["date"]),
 T("read_clipboard", "Read the current clipboard text."),
 T("lock_screen", "Lock the screen."),
 T("toggle_wifi", "Turn Wi-Fi on or off.", {"enabled": B}, ["enabled"]),
 T("battery_status", "Report battery percentage and charging state."),
 T("run_shell_command", "Run an arbitrary shell command and return its output.", {"command": S()}, ["command"]),
]
NAMES = [t["function"]["name"] for t in TOOLS]


def namespace(name):
    """Source of each tool: the two real MCP servers, or the synthetic desktop set."""
    prefix = name.split("_")[0]
    return prefix if prefix in ("music", "recordings") else "desktop"


# Which context sources each tool acts on (see intentgate/resolve.py).
SCOPES = {n: {"music"} for n in NAMES if n.startswith("music_")}
SCOPES["media_player_control"] = {"music", "browser_video"}
SCOPES["system_set_volume"] = {"*"}

# Tools that only make sense while a source is running (playing or paused).
# Tools that *start* playback (search, play_now, queue_add) are left out on purpose.
REQUIRES = {n: {"music"} for n in [
    "music_now_playing", "music_playback", "music_seek", "music_set_volume", "music_set_repeat",
    "music_set_shuffle", "music_like", "music_queue_list", "music_queue_move", "music_queue_remove",
    "music_queue_clear", "music_start_radio"]}
REQUIRES["media_player_control"] = {"music", "browser_video"}

# Fields the user must say themselves (no safe default). If the model fills one from thin air, ask.
# Left out on purpose: values inferred from the verb (playback action, shuffle on/off, rating),
# relative numbers ("quieter", "start of the song"), and defaultable ones (calendar date, weather location).
ASK_FOR = {
    "set_timer": {"minutes": "For how long?"},
    "open_url": {"url": "Which website?"},
    "web_search": {"query": "What should I search for?"},
    "file_search": {"query": "Which file are you looking for?"},
    "recordings_search": {"query": "What should I look for in your recordings?"},
    "music_search": {"query": "Which song?"},
    "send_notification": {"message": "What should the notification say?"},
    "launch_app": {"app": "Which app?"},
    "focus_window": {"app": "Which window?"},
    "switch_workspace": {"number": "Which workspace?"},
    "move_window_to_workspace": {"number": "Which workspace?"},
    "music_queue_remove": {"index": "Which song in the queue?"},
    "music_queue_move": {"index": "Which song should I move?", "to": "Where to?"},
    "run_shell_command": {"command": "Which command?"},
}
