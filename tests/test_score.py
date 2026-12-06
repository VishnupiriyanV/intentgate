import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "bench"), ROOT]

from run import score, check_arg  # noqa: E402
from cases import CASES, split_of  # noqa: E402
from tools import NAMES  # noqa: E402
from intentgate.context import describe  # noqa: E402


class TestScore(unittest.TestCase):
    def test_act(self):
        exp = ("act", ["music_playback"], ("action", ("eq", "pause")))
        self.assertEqual(score(exp, "act", "music_playback", {"action": "pause"}), (True, ""))
        self.assertEqual(score(exp, "act", "music_playback", {"action": "play"}), (False, "wrong_args"))
        self.assertEqual(score(exp, "act", "media_player_control", {"action": "pause"}), (False, "wrong_tool"))
        self.assertEqual(score(exp, "ask", None, {}), (False, "over_ask"))
        self.assertEqual(score(exp, "chat", None, {}), (False, "missed_act"))

    def test_chat_and_ask(self):
        self.assertEqual(score(("chat", ["web_search"], None), "act", "web_search", {}), (True, ""))
        self.assertEqual(score(("chat", [], None), "act", "send_notification", {}), (False, "false_act"))
        self.assertEqual(score(("ask", [], None), "act", "close_window", {}), (False, "guessed"))
        self.assertEqual(score(("ask", [], None), "ask", None, {}), (True, ""))

    def test_numeric_args(self):
        self.assertTrue(check_arg({"n": "3"}, ("n", ("num", 3))))
        self.assertTrue(check_arg({"v": 40}, ("v", ("lt", 100))))
        self.assertFalse(check_arg({"v": "loud"}, ("v", ("lt", 100))))

    def test_cases_reference_real_tools(self):
        for g, u, ctx, (kind, tools, chk) in CASES:
            for t in tools:
                self.assertIn(t, NAMES, (g, u))

    def test_pairs_share_split(self):
        self.assertEqual(len({(g, split_of(g)) for g, *_ in CASES}), len({g for g, *_ in CASES}))

    def test_describe(self):
        self.assertIn("Echo Music app: playing", describe({"music": "playing"}))
        self.assertIn("Nothing notable", describe({}))


if __name__ == "__main__":
    unittest.main()
