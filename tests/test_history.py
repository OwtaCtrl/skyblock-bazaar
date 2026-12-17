"""Daily and intraday price statistics from Skytrack quotes, kept from v1."""

import json
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from bazaar import daily_prices, intraday_changes, valid_quote

FIXTURES = Path(__file__).with_name("fixtures")


def skytrack_raw():
    payload = json.loads((FIXTURES / "skytrack/enchanted-diamond.json").read_text(encoding="utf-8"))
    return payload["bazaar"]["raw"]


def by_day(raw):
    samples = {}
    for seconds, ask, bid in raw:
        day = datetime.fromtimestamp(seconds, tz=timezone.utc).date()
        samples.setdefault(day, []).append((ask, bid))
    return samples


class ValidQuoteTest(unittest.TestCase):
    def test_requires_both_sides_and_an_uncrossed_book(self):
        self.assertTrue(valid_quote(10.0, 9.0))
        self.assertTrue(valid_quote(10.0, 10.0))
        self.assertFalse(valid_quote(None, 9.0))
        self.assertFalse(valid_quote(10.0, None))
        self.assertFalse(valid_quote(9.0, 10.0))   # crossed
        self.assertFalse(valid_quote(10.0, 0))
        self.assertFalse(valid_quote(float("inf"), 9.0))


class DailyPricesTest(unittest.TestCase):
    def test_fixture_days(self):
        results = daily_prices(by_day(skytrack_raw()))
        self.assertEqual(len(results), 2)
        first, second = results
        self.assertIsNone(first["midpoint_change_pct"])  # nothing to compare with
        self.assertIsNotNone(second["midpoint_change_pct"])
        self.assertGreater(first["paired_samples"], 200)  # about 288 five-minute quotes a day

    def test_medians_and_changes(self):
        samples = {
            date(2026, 12, 1): [(12.0, 8.0), (14.0, 10.0), (100.0, 9.0)],
            date(2026, 12, 2): [(15.0, 11.0)],
        }
        first, second = daily_prices(samples)
        self.assertEqual((first["instant_buy_price"], first["instant_sell_price"]), (14.0, 9.0))
        self.assertEqual(first["midpoint_price"], 12.0)  # median of 10, 12 and 54.5
        self.assertEqual(second["midpoint_price"], 13.0)
        self.assertAlmostEqual(second["midpoint_change_pct"], 100 / 12)
        self.assertAlmostEqual(second["instant_sell_change_pct"], 2 / 9 * 100)

    def test_gap_in_dates_breaks_the_comparison(self):
        samples = {date(2026, 12, 1): [(12.0, 8.0)], date(2026, 12, 3): [(14.0, 10.0)]}
        self.assertIsNone(daily_prices(samples)[1]["midpoint_change_pct"])

    def test_crossed_or_missing_quotes_are_skipped(self):
        samples = {date(2026, 12, 1): [(None, 8.0), (7.0, 8.0)]}
        result = daily_prices(samples)[0]
        self.assertEqual(result["paired_samples"], 0)
        self.assertIsNone(result["midpoint_price"])


class IntradayChangesTest(unittest.TestCase):
    def test_fixture_fifteen_minute_intervals(self):
        results = intraday_changes(skytrack_raw(), 15)
        # Two days of 15-minute buckets give up to 191 consecutive pairs.
        self.assertGreater(len(results), 150)
        self.assertLessEqual(len(results), 191)
        for row in results:
            self.assertLessEqual(row["minutes_between_quotes"], 30)

    def test_uses_the_last_quote_in_each_interval(self):
        base = 1_797_000_000 - 1_797_000_000 % 900   # start of a 15-minute interval
        raw = [
            (base + 60, 11.0, 9.0),      # replaced by the later quote in the same interval
            (base + 600, 12.0, 10.0),    # midpoint 11
            (base + 900 + 300, 13.2, 11.0),  # midpoint 12.1, next interval
            (base + 2700 + 60, 20.0, 18.0),  # skips an interval, so no comparison
        ]
        results = intraday_changes(raw, 15)
        self.assertEqual(len(results), 1)
        self.assertAlmostEqual(results[0]["midpoint_change_pct"], 10.0)
        self.assertAlmostEqual(results[0]["minutes_between_quotes"], 10.0)


if __name__ == "__main__":
    unittest.main()
