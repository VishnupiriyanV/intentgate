import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "bench"), ROOT]

from intentgate import checks  # noqa: E402
from tools import TOOLS, REQUIRES  # noqa: E402

BY = {t["function"]["name"]: t for t in TOOLS}


class TestChecks(unittest.TestCase):
    def test_schema_pattern(self):
        self.assertIsNotNone(checks.schema_problem(BY["music_play_now"], {"video_id": "next"}))
        self.assertIsNone(checks.schema_problem(BY["music_play_now"], {"video_id": "dQw4w9WgXcQ"}))

    def test_schema_enum_and_required(self):
        self.assertIsNotNone(checks.schema_problem(BY["music_playback"], {"action": "current"}))
        self.assertIsNotNone(checks.schema_problem(BY["music_seek"], {}))

    def test_clean_empty_optional(self):
        args = checks.clean_args(BY["music_like"], {"rating": "dislike", "video_id": ""})
        self.assertEqual(args, {"rating": "dislike"})
        self.assertIsNone(checks.schema_problem(BY["music_like"], args))

    def test_bad_optional_dropped_not_rejected(self):
        args = checks.clean_args(BY["music_start_radio"], {"video_id": "the ID of the radio"})
        self.assertEqual(args, {})
        self.assertIsNone(checks.schema_problem(BY["music_start_radio"], args))
        # a bad *required* argument still rejects the tool
        self.assertIsNotNone(checks.schema_problem(BY["music_playback"],
                             checks.clean_args(BY["music_playback"], {"action": "current"})))

    def test_absent(self):
        self.assertIsNotNone(checks.absent_problem("music_seek", {"focused_window": "Firefox"}, REQUIRES))
        self.assertIsNone(checks.absent_problem("music_seek", {"music": "paused"}, REQUIRES))
        self.assertIsNone(checks.absent_problem("music_search", {}, REQUIRES))
        self.assertIsNone(checks.absent_problem("media_player_control", {"browser_video": "playing"}, REQUIRES))


if __name__ == "__main__":
    unittest.main()
