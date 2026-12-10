import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from intentgate.missing import grounded, missing_question, vague_referent  # noqa: E402

TIMER = {"function": {"name": "set_timer", "description": "Start a countdown timer.",
                      "parameters": {"properties": {"minutes": {"type": "number"}}, "required": ["minutes"]}}}
FILES = {"function": {"name": "file_search", "description": "Find files on this computer by name or content.",
                      "parameters": {"properties": {"query": {"type": "string"}}, "required": ["query"]}}}
ASK = {"set_timer": {"minutes": "For how long?"}, "file_search": {"query": "Which file?"}}


class TestMissing(unittest.TestCase):
    def test_numbers(self):
        self.assertTrue(grounded(10, "timer for 10 minutes"))
        self.assertTrue(grounded(2, "remove the third song"))
        self.assertFalse(grounded(5, "start a timer"))

    def test_text(self):
        self.assertTrue(grounded("https://reddit.com", "open reddit.com"))
        self.assertTrue(grounded("resume.pdf", "find my resume pdf"))
        self.assertFalse(grounded("https://www.google.com", "open a website"))
        self.assertFalse(grounded("something", "google something for me"))

    def test_question(self):
        self.assertEqual(missing_question(TIMER, {"minutes": 5}, "start a timer", ASK), "For how long?")
        self.assertIsNone(missing_question(TIMER, {"minutes": 5}, "timer for five minutes", ASK))
        self.assertEqual(missing_question(FILES, {"query": "file"}, "find a file", ASK), "Which file?")
        self.assertEqual(missing_question(TIMER, {}, "start a timer", ASK), "For how long?")

    def test_any_script(self):
        self.assertTrue(grounded("서울", "서울 날씨 알려줘"))
        self.assertTrue(grounded("đường Lê Lợi", "đặt xe tới đường Lê Lợi"))
        self.assertFalse(grounded("부산", "서울 날씨 알려줘"))

    def test_dates(self):
        self.assertTrue(grounded("2024-03-09", "book it for March 9th"))
        self.assertTrue(grounded("09/03", "on the 9th of March"))
        self.assertFalse(grounded("2024-03-09", "book a table"))

    def test_vague_with_antecedent(self):
        self.assertFalse(vague_referent("find the song 'Blue Moon' and play it on the speaker", {}))
        self.assertFalse(vague_referent("look up a comedy film with Peter Sellers in it", {}))
        self.assertTrue(vague_referent("turn it off", {}))
        self.assertTrue(vague_referent("search for it", {}))

    def test_exact_numbers(self):
        self.assertFalse(grounded(1, "fetch the news articles for Diablo 4"))
        self.assertTrue(grounded(25, "set the volume to twenty five"))
        self.assertTrue(grounded(100.0, "send $100 to Mary"))
        self.assertTrue(grounded(2.5, "zoom to 2.5"))
        self.assertTrue(grounded(30, "rewind thirty seconds"))
        self.assertTrue(grounded(3, "play the third one"))
        self.assertFalse(grounded("2022-03-15", "check out on March 16, 2022"))
        self.assertTrue(grounded("2023-03-14", "a flight on March 14th"))
        self.assertTrue(grounded("09:00", "leave around 09:00 in the morning"))

    def test_codes(self):
        self.assertTrue(grounded("TSLA,GOOGL", "stock price for Tesla and Google"))
        self.assertTrue(grounded("fr", "the news in French"))
        self.assertFalse(grounded("AAPL", "get the current stock price for me"))
        self.assertFalse(grounded("en", "find events near me"))
        self.assertFalse(grounded("fr", "flights from here"))

    def test_vague(self):
        self.assertTrue(vague_referent("shut it off", {}))
        self.assertTrue(vague_referent("get rid of that", {}))
        self.assertFalse(vague_referent("close this window", {}))
        self.assertFalse(vague_referent("what song is this", {"music": "playing"}))
        self.assertFalse(vague_referent("set a countdown", {}))


if __name__ == "__main__":
    unittest.main()
