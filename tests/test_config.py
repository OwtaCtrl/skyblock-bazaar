"""Settings from settings.toml, and the weekly heartbeat line."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from skyblock import config, heartbeat, settings


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "settings.toml"

    def tearDown(self):
        self.folder.cleanup()

    def load(self, text):
        self.path.write_text(text, encoding="utf-8")
        return config.load(self.path)

    def test_the_repository_file_loads_cleanly(self):
        parsed, watched, problems = config.load(config.DEFAULT_PATH)
        self.assertEqual(problems, [])
        self.assertEqual(watched, settings.DEFAULT_WATCHED)
        self.assertEqual(parsed, settings.Settings())

    def test_values_and_watched_items(self):
        parsed, watched, problems = self.load(
            'forge_slots = 5\nquick_forge = "20%"\nwatched_items = ["perfect ruby", " ", "ROUGH_JADE_GEM"]\n')
        self.assertEqual(problems, [])
        self.assertEqual((parsed.forge_slots, parsed.quick_forge), (5, 0.2))
        self.assertEqual(watched, ["perfect ruby", "ROUGH_JADE_GEM"])

    def test_missing_values_use_defaults(self):
        parsed, watched, problems = self.load("")
        self.assertEqual((parsed, watched, problems), (settings.Settings(), settings.DEFAULT_WATCHED, []))

    def test_problems_are_reported_and_defaults_used(self):
        parsed, watched, problems = self.load(
            'order_slots = "many"\ncolour = "blue"\nwatched_items = "PERFECT_RUBY_GEM"\n')
        self.assertEqual(parsed.order_slots, settings.Settings().order_slots)
        self.assertEqual(watched, settings.DEFAULT_WATCHED)
        self.assertEqual(len(problems), 3)
        self.assertTrue(any("colour" in problem for problem in problems))
        self.assertTrue(any("Order slots" in problem for problem in problems))

    def test_invalid_toml_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "isn't valid TOML"):
            self.load("forge_slots = = 5")


class HeartbeatTest(unittest.TestCase):
    TODAY = date(2026, 12, 29)

    def test_a_week_old_line_is_updated(self):
        text = f"# Title\n\n{heartbeat.PREFIX}2026-12-22\n\nMore text.\n"
        updated, changed = heartbeat.refresh(text, self.TODAY)
        self.assertTrue(changed)
        self.assertEqual(updated, f"# Title\n\n{heartbeat.PREFIX}2026-12-29\n\nMore text.\n")

    def test_a_recent_line_is_left_alone(self):
        text = f"{heartbeat.PREFIX}2026-12-23\n"
        self.assertEqual(heartbeat.refresh(text, self.TODAY), (text, False))

    def test_a_missing_line_is_added_at_the_end(self):
        updated, changed = heartbeat.refresh("# Title\n", self.TODAY)
        self.assertTrue(changed)
        self.assertEqual(updated, f"# Title\n\n{heartbeat.PREFIX}2026-12-29\n")

    def test_the_readme_has_the_line(self):
        readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
        self.assertIsNotNone(heartbeat.LINE.search(readme))


if __name__ == "__main__":
    unittest.main()
