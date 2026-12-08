"""Follow-up turn logic, with the layer and context stubbed (no Ollama needed)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from examples.demo import assistant  # noqa: E402


class FakeLayer:
    def __init__(self, table):
        self.table, self.seen = table, []

    def decide(self, model, utterance, ctx):
        self.seen.append(utterance)
        return dict(self.table.get(utterance, {"kind": "chat", "text": "?"}))


def bot(table, confirm=()):
    b = assistant.Assistant.__new__(assistant.Assistant)
    b.config = {"confirm": list(confirm), "servers": {}}
    b.model, b.servers, b.route, b.by_name, b.pending = "m", {}, {}, {}, None
    b.layer = FakeLayer(table)
    return b


class TestFollowUp(unittest.TestCase):
    def test_missing_detail_answer_is_combined(self):
        b = bot({"start a timer": {"kind": "ask", "text": "For how long?"},
                 "start a timer, five minutes": {"kind": "act", "tool": "set_timer", "args": {"minutes": 5}}})
        self.assertEqual(b.handle("start a timer", ctx={})["say"], "For how long?")
        r = b.handle("five minutes", ctx={})
        self.assertEqual(r["decision"]["tool"], "set_timer")
        self.assertIsNone(b.pending)

    def test_pronoun_answer_replaces_it(self):
        b = bot({"shut it off": {"kind": "ask", "text": 'What do you mean by "it"?', "pronoun": "it"},
                 "shut the wifi off": {"kind": "act", "tool": "toggle_wifi", "args": {"enabled": False}}})
        b.handle("shut it off", ctx={})
        self.assertEqual(b.handle("the wifi", ctx={})["decision"]["tool"], "toggle_wifi")

    def test_correction_to_confirm(self):
        b = bot({"shut it off": {"kind": "act", "tool": "close_window", "args": {}},
                 "shut the wifi off": {"kind": "act", "tool": "toggle_wifi", "args": {"enabled": False}}},
                confirm=["close_window"])
        b.handle("shut it off", ctx={})
        self.assertEqual(b.handle("the wifi", ctx={})["decision"]["tool"], "toggle_wifi")

    def test_cancel(self):
        b = bot({"launch an app": {"kind": "ask", "text": "Which app?"}})
        b.handle("launch an app", ctx={})
        self.assertEqual(b.handle("never mind", ctx={})["say"], "Okay.")
        self.assertEqual(b.layer.seen, ["launch an app"])

    def test_long_answer_is_a_new_request(self):
        b = bot({"launch an app": {"kind": "ask", "text": "Which app?"}})
        b.handle("launch an app", ctx={})
        b.handle("actually what is the weather like in london today", ctx={})
        self.assertEqual(b.layer.seen[-1], "actually what is the weather like in london today")

    def test_confirm(self):
        act = {"kind": "act", "tool": "close_window", "args": {}}
        b = bot({"close it": act}, confirm=["close_window"])
        self.assertEqual(b.handle("close it", ctx={})["decision"]["kind"], "confirm")
        r = b.handle("yes", ctx={})
        self.assertEqual(r["decision"]["tool"], "close_window")
        self.assertIn("dry run", r["say"])
        b.handle("close it", ctx={})
        self.assertEqual(b.handle("no", ctx={})["decision"]["kind"], "chat")

    def test_source_answer_picks_tool(self):
        b = bot({"pause": {"kind": "ask", "text": "Do you mean the music or the video?",
                           "options": {"music": "music_playback", "browser_video": "media_player_control"}}})
        b.by_name = {"media_player_control": {"function": {"name": "media_player_control"}}}
        assistant.resolve.refill_args = lambda model, utt, schema, system: {"action": "pause"}
        b.handle("pause", ctx={})
        r = b.handle("the video", ctx={})
        self.assertEqual((r["decision"]["tool"], r["decision"]["args"]), ("media_player_control", {"action": "pause"}))


if __name__ == "__main__":
    unittest.main()
