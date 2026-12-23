"""The layer's control flow with the model stubbed (no Ollama needed). Most cases are bugs found in the
2026-12-23 audit: a crash on an invented tool, and paths that acted on details the user never gave."""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from intentgate import Layer, checks, egate, missing, ollama  # noqa: E402


def tool(name, props, required, desc=""):
    return {"name": name, "description": desc or name,
            "parameters": {"type": "object", "properties": props, "required": required}}


S, I = {"type": "string"}, {"type": "integer"}
TOOLS = [tool("set_timer", {"minutes": I}, ["minutes"]), tool("open_url", {"url": S}, ["url"]),
         tool("matches", {"date": S}, ["date"]),
         tool("music_set_volume", {"level": I}, ["level"]), tool("system_set_volume", {"level": I}, ["level"])]
SCOPES = {"music_set_volume": {"music"}, "system_set_volume": {"*"}}


class LayerFlow(unittest.TestCase):
    def setUp(self):
        self.saved, self.sent = (ollama.chat, ollama.embed), []
        ollama.embed = lambda texts, model=None: [[1.0, 0.0]] * len(texts)

    def tearDown(self):
        ollama.chat, ollama.embed = self.saved

    def layer(self, *replies, **kw):
        """replies: a string is a text reply, a (name, args) pair is a tool call; one per model call"""
        it = iter(replies)

        def chat(model, messages, tools=None, **_):
            self.sent.append(messages)
            r = next(it)
            return {"message": {"content": r} if isinstance(r, str) else
                    {"tool_calls": [{"function": {"name": r[0], "arguments": r[1]}}]}}
        ollama.chat = chat
        return Layer.recommended(TOOLS, use_gate=False, **kw)

    def test_invented_tool_is_declined(self):
        self.assertEqual(self.layer(("nope", {})).decide("m", "do a thing")["kind"], "chat")

    def test_second_pick_is_checked_too(self):
        layer = self.layer(("music_set_volume", {"level": 3}), ("open_url", {"url": "http://guess.example"}),
                           requires={"music_set_volume": {"music"}})
        d = layer.decide("m", "level 3 please")
        self.assertEqual((d["kind"], d["missing"]), ("ask", ["url"]))

    def test_switch_keeps_known_details(self):
        d = self.layer(("music_set_volume", {"level": 30}), "hmm", scopes=SCOPES).decide(
            "m", "volume to 30", {"browser_video": "playing"})
        self.assertEqual((d["tool"], d["args"]), ("system_set_volume", {"level": 30}))

    def test_number_words_become_numbers(self):
        d = self.layer(("set_timer", {"minutes": "ten"})).decide("m", "timer for ten minutes")
        self.assertEqual(d["args"], {"minutes": 10})
        self.assertEqual(checks.clean_args({"function": TOOLS[0]}, {"minutes": "2.5"}), {"minutes": "2.5"})

    def test_answer_fills_the_missing_detail(self):
        layer = self.layer(("set_timer", {"minutes": 5}), ("set_timer", {"minutes": 10}))
        d = layer.decide("m", "start a timer")
        self.assertEqual((d["kind"], d["tool"], d["missing"]), ("ask", "set_timer", ["minutes"]))
        d = layer.answer("m", d, "ten")
        self.assertEqual((d["kind"], d["args"]), ("act", {"minutes": 10}))

    def test_answer_is_not_asked_again_for_its_wording(self):
        layer = self.layer(("open_url", {"url": "http://x.example"}), ("open_url", {"url": "https://google.com"}))
        d = layer.answer("m", layer.decide("m", "open a website"), "google")
        self.assertEqual(d["kind"], "act")

    def test_answer_that_leaves_it_empty_asks_again(self):
        layer = self.layer(("set_timer", {}), "hmm", ("set_timer", {"minutes": 4}))
        d = layer.answer("m", layer.decide("m", "start a timer"), "not sure")
        self.assertEqual(d["kind"], "ask")
        self.assertEqual(layer.answer("m", d, "four")["args"], {"minutes": 4})

    def test_answer_picks_between_look_alikes(self):
        layer = self.layer(("music_set_volume", {"level": 30}), ("system_set_volume", {"level": 30}), scopes=SCOPES)
        d = layer.decide("m", "volume to 30", {"music": "playing", "browser_video": "playing"})
        self.assertIn("options", d)
        self.assertEqual(layer.answer("m", d, "the video")["tool"], "system_set_volume")

    def test_history_counts_as_said(self):
        turns = [{"role": "user", "content": "I need ten minutes for the pasta"}, {"role": "assistant", "content": "Okay."}]
        layer = self.layer(("set_timer", {"minutes": 10}))
        self.assertEqual(layer.decide("m", "set a timer for that", history=turns)["kind"], "act")
        self.assertEqual(self.sent[0][1:3], turns)

    def test_follow_up_skips_the_chat_gate(self):
        layer = self.layer(("set_timer", {"minutes": 10}))
        layer.use_gate, saved = True, egate.route
        egate.route = lambda *a, **k: "chat"
        try:
            d = layer.decide("m", "make it ten minutes", history=[{"role": "user", "content": "start a timer"}])
        finally:
            egate.route = saved
        self.assertEqual(d["kind"], "act")

    def test_what_the_assistant_said_does_not_count(self):
        turns = [{"role": "assistant", "content": "Try ten minutes."}]
        self.assertEqual(self.layer(("set_timer", {"minutes": 10})).decide("m", "start a timer", history=turns)["kind"], "ask")

    def test_tomorrow_needs_a_known_date(self):
        day = datetime.date(2026, 12, 23)  # a Wednesday
        pick = ("matches", {"date": "2026-12-24"})
        self.assertEqual(self.layer(pick, today=day).decide("m", "matches tomorrow")["kind"], "act")
        self.assertIn("Wednesday, 2026-12-23", self.sent[0][0]["content"])
        self.assertEqual(self.layer(pick, today=None).decide("m", "matches tomorrow")["kind"], "ask")
        self.assertEqual(self.layer(("matches", {"date": "2023-10-05"}), today=day).decide("m", "matches tomorrow")["kind"], "ask")
        self.assertEqual(self.layer(("matches", {"date": "25/12/2026"}), today=day).decide("m", "matches on friday")["kind"], "act")

    def test_never_ask(self):
        d = self.layer(("open_url", {"url": "http://x.example"}), never_ask={"url"}).decide("m", "open a website")
        self.assertEqual(d["kind"], "act")

    def test_own_system_prompt(self):
        self.layer(("set_timer", {"minutes": 1}), system="You run a kitchen.").decide("m", "timer 1 minute")
        self.assertTrue(self.sent[0][0]["content"].startswith("You run a kitchen."))


class Questions(unittest.TestCase):
    def test_label_comes_from_the_description(self):
        def q(name, desc):
            return missing._field_label(name, {"description": desc})
        self.assertEqual(q("symb", "The stock symbol representing the company whose earnings are fetched."), "stock symbol")
        self.assertEqual(q("checkin", 'The check-in date in the format "YYYY-MM-DD".'), "check-in date")
        self.assertEqual(q("userId", ""), "user Id")
        self.assertEqual(q("query", "Searches everything in the shop"), "query")


if __name__ == "__main__":
    unittest.main()
