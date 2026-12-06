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

    def test_vague(self):
        self.assertTrue(vague_referent("shut it off", {}))
        self.assertTrue(vague_referent("get rid of that", {}))
        self.assertFalse(vague_referent("close this window", {}))
        self.assertFalse(vague_referent("what song is this", {"music": "playing"}))
        self.assertFalse(vague_referent("set a countdown", {}))


if __name__ == "__main__":
    unittest.main()
