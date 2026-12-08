"""Voice helpers that need no audio libraries."""
import array
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from examples.demo.voice import rms, spoken  # noqa: E402


class TestVoice(unittest.TestCase):
    def test_spoken_dry_run(self):
        r = {"decision": {"kind": "act", "tool": "set_timer"}, "ran": False, "say": "(dry run) set_timer {}"}
        self.assertEqual(spoken(r), "I would run set timer.")

    def test_spoken_json_result(self):
        r = {"decision": {"kind": "act", "tool": "x"}, "ran": True, "say": '{"a": 1}'}
        self.assertEqual(spoken(r), "Done.")

    def test_spoken_first_line(self):
        r = {"decision": {"kind": "act", "tool": "x"}, "ran": True, "say": "Battery 80%.\nmore"}
        self.assertEqual(spoken(r), "Battery 80%.")

    def test_rms(self):
        self.assertEqual(rms(array.array("h", [0] * 10).tobytes()), 0)
        self.assertAlmostEqual(rms(array.array("h", [100, -100]).tobytes()), 100)


if __name__ == "__main__":
    unittest.main()
