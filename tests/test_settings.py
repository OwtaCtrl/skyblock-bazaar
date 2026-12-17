import dataclasses
import unittest

from skyblock import settings
from skyblock.settings import FIELDS, Settings, parse


class ParseTest(unittest.TestCase):
    def test_nothing_typed_gives_the_defaults(self):
        self.assertEqual(parse({}), (Settings(), []))
        self.assertEqual(parse({"order_slots": None, "tax_rate": "  "}), (Settings(), []))

    def test_every_setting_has_a_row_on_the_tab(self):
        self.assertEqual(set(FIELDS), {field.name for field in dataclasses.fields(Settings)})

    def test_values_as_spreadsheets_store_them(self):
        values, problems = parse({"tax_rate": 0.01, "order_slots": 28.0, "quick_forge": "25%",
                                  "spike_min_move": "2,5%", "claims_go_to_sacks": True,
                                  "sell_offer_cap_coins": "2 000 000 000",
                                  "thin_top_minutes": "7.5"})
        self.assertEqual(problems, [])
        self.assertEqual(values.tax_rate, 0.01)
        self.assertEqual(values.order_slots, 28)
        self.assertIsInstance(values.order_slots, int)
        self.assertAlmostEqual(values.quick_forge, 0.25)
        self.assertAlmostEqual(values.spike_min_move, 0.025)
        self.assertIs(values.claims_go_to_sacks, True)
        self.assertEqual(values.sell_offer_cap_coins, 2e9)
        self.assertEqual(values.thin_top_minutes, 7.5)

    def test_yes_and_no_words(self):
        for word, expected in (("yes", True), ("FALSE", False), (1, True), (0, False),
                               ("Sant", True)):
            self.assertIs(parse({"claims_go_to_sacks": word})[0].claims_go_to_sacks, expected)

    def test_a_bad_value_keeps_the_default_and_says_why(self):
        cases = {
            "order_slots": ("abc", "should be a number"),
            "free_inventory_slots": (12.5, "should be a whole number"),
            "quick_forge": (1.5, "should be at most 99%"),
            "tax_rate": (-0.01, "should be at least 0%"),
            "claims_go_to_sacks": ("maybe", "should be TRUE or FALSE"),
            "volatility_days": (2, "should be at least 3"),
            "stack_size": (True, "should be a number"),
        }
        for key, (raw, reason) in cases.items():
            values, problems = parse({key: raw})
            self.assertEqual(getattr(values, key), getattr(Settings(), key), key)
            self.assertEqual(len(problems), 1, key)
            self.assertIn(FIELDS[key].label, problems[0])
            self.assertIn(reason, problems[0])

    def test_one_bad_value_doesnt_discard_the_others(self):
        values, problems = parse({"order_slots": "lots", "quick_forge": 0.2})
        self.assertEqual((values.order_slots, values.quick_forge), (21, 0.2))
        self.assertEqual(problems, ["Settings: Order slots is 'lots', which should be a number. "
                                    "Using 21 until it is fixed."])

    def test_default_watch_list_is_the_main_gems(self):
        self.assertEqual(len(settings.DEFAULT_WATCHED), 12)
        self.assertIn("PERFECT_RUBY_GEM", settings.DEFAULT_WATCHED)
        self.assertIn("FLAWLESS_JADE_GEM", settings.DEFAULT_WATCHED)


if __name__ == "__main__":
    unittest.main()
