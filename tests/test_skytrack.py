import unittest

from skyblock import skytrack
from support import load


class SkytrackTest(unittest.TestCase):
    def test_slugs(self):
        self.assertEqual(skytrack.slug("ENCHANTED_DIAMOND"), "enchanted-diamond")
        self.assertEqual(skytrack.slug("INK_SACK:3"), "ink-sack.3")
        self.assertEqual(skytrack.url("BOOSTER_COOKIE"),
                         "https://skytrack.twango.dev/data/items/booster-cookie.json")

    def test_fixture_samples(self):
        payload = load("skytrack/enchanted-diamond.json")
        samples = skytrack.parse_samples(payload)
        self.assertEqual(len(samples), len(payload["bazaar"]["raw"]))
        first = payload["bazaar"]["raw"][0]
        self.assertEqual(samples[0][0], first[0] * 1000)

    def test_missing_prices_become_none_and_bad_rows_fail(self):
        payload = {"bazaar": {"raw": [[100, 5, None], [200, 0, 4.5]]}}
        self.assertEqual(skytrack.parse_samples(payload),
                         [(100_000, 5.0, None), (200_000, None, 4.5)])
        for row in ([100, 5], ["noon", 5, 4], "row"):
            with self.subTest(row), self.assertRaises(ValueError):
                skytrack.parse_samples({"bazaar": {"raw": [row]}})


if __name__ == "__main__":
    unittest.main()
