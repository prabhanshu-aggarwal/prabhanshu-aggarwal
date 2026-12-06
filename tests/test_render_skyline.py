import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import render_skyline as skyline  # noqa: E402


class ReplayTest(unittest.TestCase):
    def test_replaying_an_event_leaves_lit_windows_unchanged(self):
        before = skyline.handle_events(skyline.EVENT_STREAM)
        lit_before = skyline.lit_windows_at(before.accepted, seconds=99)

        # Redeliver every accepted event a second time, much later.
        replays = tuple(
            skyline.Event(e.event_id, e.arrives_at + 10, e.destination) for e in before.accepted
        )
        after = skyline.handle_events(skyline.EVENT_STREAM + replays)

        self.assertEqual(skyline.lit_windows_at(after.accepted, seconds=99), lit_before)
        self.assertEqual(after.accepted, before.accepted)
        self.assertEqual(len(after.duplicates), len(before.duplicates) + len(replays))


if __name__ == "__main__":
    unittest.main()
