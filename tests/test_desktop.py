import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from examples.demo.desktop import status_from_text  # noqa: E402


class TestStatus(unittest.TestCase):
    def test_json(self):
        self.assertEqual(status_from_text('{"state": "playing"}'), "playing")
        self.assertEqual(status_from_text('{"is_playing": false}'), "paused")

    def test_prose(self):
        self.assertEqual(status_from_text("Paused: Song X"), "paused")
        self.assertIsNone(status_from_text("nothing in the queue"))


if __name__ == "__main__":
    unittest.main()
