"""skyblock.history: daily baselines, volatility and intraday statistics."""

import unittest
from datetime import date, datetime, timezone

from skyblock import history

MINUTE_MS = 60_000
DAY_MS = 24 * 60 * MINUTE_MS


def at(day, hour=12, minute=0):
    return int(datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc).timestamp() * 1000)


def every_5_minutes(prices, start_ms=at(1)):
    """Samples with the given asks, bids one below."""
    return [(start_ms + index * 5 * MINUTE_MS, price, price - 1) for index, price in enumerate(prices)]


class DailyTest(unittest.TestCase):
    def test_medians_from_paired_quotes_only(self):
        samples = [(at(1, 1), 12.0, 8.0), (at(1, 2), 14.0, 10.0), (at(1, 3), 100.0, 9.0),
                   (at(1, 4), None, 9.0), (at(1, 5), 7.0, 8.0),  # one-sided and crossed: skipped
                   (at(2), 15.0, 11.0)]
        days = history.daily(samples)
        self.assertEqual(list(days), [date(2026, 12, 1), date(2026, 12, 2)])
        first = days[date(2026, 12, 1)]
        self.assertEqual((first.ask, first.bid, first.mid, first.samples), (14.0, 9.0, 12.0, 3))


class BaselineTest(unittest.TestCase):
    def setUp(self):
        self.days = history.daily([(at(day), 10.0 + day, 9.0 + day) for day in (1, 2, 3, 5, 9, 10)])

    def test_uses_completed_days_before_the_reference_day(self):
        result = history.baseline(self.days, date(2026, 12, 10), 7)
        # Days 3 to 9: 3, 5 and 9 have quotes. Day 10 itself is excluded.
        self.assertEqual((result.days, result.window), (3, 7))
        self.assertEqual(result.ask, 15.0)
        self.assertEqual(result.mid, 14.5)

    def test_no_history(self):
        result = history.baseline(self.days, date(2026, 12, 1), 3)
        self.assertEqual((result.mid, result.days), (None, 0))


class VolatilityTest(unittest.TestCase):
    def test_standard_deviation_of_consecutive_daily_changes(self):
        mids = {1: 100, 2: 110, 3: 99, 4: 108.9, 6: 50}  # day 5 missing breaks the 4 -> 6 change
        days = history.daily([(at(day), mid + 1, mid - 1) for day, mid in mids.items()])
        result = history.daily_volatility(days, date(2026, 12, 7), 30)
        changes = [0.10, -0.10, 0.10]
        mean = sum(changes) / 3
        expected = (sum((change - mean) ** 2 for change in changes) / 2) ** 0.5
        self.assertAlmostEqual(result, expected)

    def test_needs_three_changes(self):
        days = history.daily([(at(day), 11.0, 9.0) for day in (1, 2, 3)])
        self.assertIsNone(history.daily_volatility(days, date(2026, 12, 4), 30))


class MoveFrequencyTest(unittest.TestCase):
    def test_counts_moves_within_the_horizon(self):
        # Asks 100 for an hour, then a 10% drop that recovers half an hour later.
        prices = [100.0] * 12 + [90.0] * 6 + [100.0] * 12
        samples = every_5_minutes(prices)
        moves = history.move_frequency(samples, 30 * MINUTE_MS, 0.05, side="ask")
        self.assertEqual(moves.windows, len(prices) - 6)  # the last 6 have no sample 30 min later
        self.assertEqual(moves.down, 6)   # starts 30 min before the drop through the last sample before it
        self.assertEqual(moves.up, 6)     # starts in the dip, ending after the recovery
        self.assertAlmostEqual(moves.down_share, 6 / 24)

    def test_gaps_are_not_compared_across(self):
        samples = every_5_minutes([100.0] * 3)
        samples.append((samples[-1][0] + 3 * 60 * MINUTE_MS, 50.0, 49.0))  # three hours later
        moves = history.move_frequency(samples, 30 * MINUTE_MS, 0.05)
        self.assertEqual(moves.down, 0)

    def test_short_horizons_use_one_sample_interval(self):
        samples = every_5_minutes([100.0, 80.0])
        self.assertEqual(history.move_frequency(samples, 1000, 0.1).down, 1)


class ChangeRateTest(unittest.TestCase):
    def test_changes_per_covered_hour(self):
        samples = every_5_minutes([100.0, 100.0, 101.0, 101.0, 99.0])  # 2 changes in 20 minutes
        self.assertAlmostEqual(history.change_rate(samples, "ask"), 6.0)

    def test_gaps_do_not_count_as_covered_time(self):
        samples = every_5_minutes([100.0, 101.0])
        samples.append((samples[-1][0] + 2 * 60 * MINUTE_MS, 50.0, 49.0))
        self.assertAlmostEqual(history.change_rate(samples, "bid"), 12.0)
        self.assertIsNone(history.change_rate(samples[:1], "ask"))


if __name__ == "__main__":
    unittest.main()
