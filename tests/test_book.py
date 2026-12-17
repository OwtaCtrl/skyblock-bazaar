import unittest

from skyblock.book import fill, outbid, price_after, undercut

ASKS = [(100.0, 3, 1), (101.0, 5, 2), (110.0, 10, 4)]


class FillTest(unittest.TestCase):
    def test_walks_the_book(self):
        result = fill(ASKS, 6)
        self.assertEqual((result.units, result.coins, result.worst_price), (6, 3 * 100 + 3 * 101, 101.0))
        self.assertTrue(result.complete)
        self.assertAlmostEqual(result.average, 100.5)

    def test_runs_out_of_visible_depth(self):
        result = fill(ASKS, 50)
        self.assertEqual(result.units, 18)
        self.assertFalse(result.complete)

    def test_empty_side(self):
        result = fill([], 5)
        self.assertEqual((result.units, result.average, result.worst_price), (0, None, None))


class PriceAfterTest(unittest.TestCase):
    def test_skips_listings_that_flow_would_use_up(self):
        self.assertEqual(price_after(ASKS, 0), 100.0)
        self.assertEqual(price_after(ASKS, 2.5), 100.0)
        self.assertEqual(price_after(ASKS, 3), 101.0)
        self.assertEqual(price_after(ASKS, 8), 110.0)

    def test_deepest_visible_price_when_the_book_runs_out(self):
        self.assertEqual(price_after(ASKS, 1000), 110.0)
        self.assertIsNone(price_after([], 0))


class TickTest(unittest.TestCase):
    def test_one_tick_better(self):
        self.assertEqual(outbid(18.0), 18.1)
        self.assertEqual(undercut(18.0), 17.9)
        self.assertEqual(outbid(1_391_962.3), 1_391_962.4)
        self.assertEqual(undercut(1_449_999.7), 1_449_999.6)


if __name__ == "__main__":
    unittest.main()
