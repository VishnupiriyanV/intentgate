import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from intentgate.resolve import resolve  # noqa: E402

SCOPES = {"music_set_volume": {"music"}, "system_set_volume": {"*"},
          "music_playback": {"music"}, "music_play_now": {"music"},
          "media_player_control": {"music", "browser_video"}}
VOL = ["music_set_volume", "system_set_volume"]
MUSIC, VIDEO = {"music": "playing"}, {"browser_video": "playing"}
BOTH = {**MUSIC, **VIDEO}


class TestResolve(unittest.TestCase):
    def test_volume(self):
        self.assertEqual(resolve("system_set_volume", MUSIC, ["system_set_volume", "music_set_volume"], SCOPES),
                         ("switch", "music_set_volume"))
        self.assertEqual(resolve("music_set_volume", VIDEO, VOL, SCOPES), ("switch", "system_set_volume"))
        self.assertEqual(resolve("music_set_volume", {"on_call": True}, VOL, SCOPES), ("switch", "system_set_volume"))
        verdict, q = resolve("music_set_volume", BOTH, VOL, SCOPES)
        self.assertEqual(verdict, "ask")
        self.assertIn("the music", q)
        self.assertIn("the video", q)

    def test_nothing_active_keeps_pick(self):
        self.assertEqual(resolve("music_set_volume", {}, VOL, SCOPES), ("keep", "music_set_volume"))

    def test_playback_stays_on_pick(self):
        # music_play_now is also music-scoped but must not steal a correct pick
        group = ["music_playback", "media_player_control"]
        self.assertEqual(resolve("music_playback", MUSIC, group, SCOPES), ("keep", "music_playback"))
        self.assertEqual(resolve("music_playback", VIDEO, group, SCOPES), ("switch", "media_player_control"))
        self.assertEqual(resolve("music_playback", BOTH, group, SCOPES)[0], "ask")

    def test_unscoped_group_untouched(self):
        self.assertEqual(resolve("web_search", BOTH, ["web_search", "recordings_search"], SCOPES),
                         ("keep", "web_search"))


if __name__ == "__main__":
    unittest.main()
