import unittest
from datetime import datetime, timezone

from skyblock import hypixel, market, profile, skytrack, store
from skyblock.book import outbid, undercut
from skyblock.settings import Settings
from support import load

DAY_MS = 24 * 3600 * 1000
NOW = int(datetime(2026, 12, 20, 12, tzinfo=timezone.utc).timestamp() * 1000)


def summary(ask, bid, buys_7d=1680, sells_7d=1680, **extra):
    """A book summary with 10 instant buys and 10 instant sells per hour by default."""
    row = {"product_id": "TEST_ITEM", "ask": ask, "bid": bid,
           "ask_units_top": 0, "bid_units_top": 0, "ask_orders_1pct": 0, "bid_orders_1pct": 0,
           "instant_buys_7d": buys_7d, "instant_sells_7d": sells_7d}
    row.update(extra)
    return row


def book(asks, bids, **extra):
    top = summary(asks[0][0] if asks else None, bids[0][0] if bids else None, **extra)
    return market.Book(NOW, top, asks, bids)


class FixtureProfileTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.snapshot = hypixel.parse_bazaar(load("hypixel_bazaar.json"))
        store.save_snapshot(self.db, self.snapshot, fetched_ms=1)
        _, items = hypixel.parse_items(load("hypixel_items.json"))
        store.replace_items(self.db, items)
        store.save_samples(self.db, "ENCHANTED_DIAMOND", "skytrack",
                           skytrack.parse_samples(load("skytrack/enchanted-diamond.json")))

    def tearDown(self):
        self.db.close()

    def build(self, product, quantity):
        return profile.build(self.db, market.stored_book(self.db, product), product, quantity)

    def test_enchanted_diamond(self):
        item = self.build("ENCHANTED_DIAMOND", 100)
        summary = item.book.summary
        self.assertEqual(item.name, "Enchanted Diamond")
        self.assertAlmostEqual(item.instant_buys_per_hour, summary["instant_buys_7d"] / 168)
        self.assertAlmostEqual(item.sell_offer_hours, 100 / item.instant_buys_per_hour)
        self.assertAlmostEqual(item.buy_order_hours, 100 / item.instant_sells_per_hour)
        self.assertEqual((item.flip.buy_price, item.flip.sell_price),
                         (outbid(summary["bid"]), undercut(summary["ask"])))
        # The fixture holds the two completed days before capture.
        self.assertEqual(item.baseline7.days, 2)
        self.assertIn("Only 2 of the last 7 days have price history.", item.data_notes)
        self.assertGreater(item.dense_days, 1.5)
        self.assertIsNotNone(item.bid_changes_per_hour)

    def test_forge_time_with_quick_forge_and_the_mayor(self):
        store.replace_recipes(self.db, [{"output_id": "PERFECT_RUBY_GEM", "kind": "forge",
                                         "output_count": 1, "duration_s": 72_000,
                                         "requirement": None, "inputs": {"FLAWLESS_RUBY_GEM": 5}}])
        store.save_mayor(self.db, 1, {"year": 1, "mayor": "Cole", "minister": None,
                                      "current_election": None,
                                      "perks": [{"holder": "mayor", "name": "Molten Forge",
                                                 "description": "Decrease the time it takes to forge items by 25%."}]})
        item = self.build("PERFECT_RUBY_GEM", 1)
        self.assertEqual((item.forge_base_hours, item.mayor_forge_reduction), (20.0, 0.25))
        self.assertAlmostEqual(item.forge_hours, 10.5)
        self.assertIsNone(self.build("ENCHANTED_DIAMOND", 1).forge_hours)

    def test_npc_price_sets_the_exit_floor_for_end_stone_idols(self):
        item = self.build("ENDSTONE_IDOL", 1)
        self.assertEqual(item.npc_price, 1_000_000)
        self.assertGreaterEqual(item.exit.best, 1_000_000)

    def test_no_history_at_all(self):
        item = self.build("BOOSTER_COOKIE", 1)
        self.assertEqual(item.dense_days, 0)
        self.assertTrue(any(note.startswith("No price history") for note in item.data_notes))
        self.assertTrue(any(note.startswith("No 5-minute history") for note in item.data_notes))
        self.assertEqual(item.flags, [])


class FlagTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")

    def tearDown(self):
        self.db.close()

    def build(self, item_book, quantity=1, settings=Settings(), **options):
        return profile.build(self.db, item_book, "TEST_ITEM", quantity, settings, **options)

    def add_history(self, mids, noise=0.01):
        """Daily quotes before NOW with alternating moves of `noise`."""
        samples = []
        for offset, mid in enumerate(mids, start=1):
            mid *= 1 + noise * (-1) ** offset
            samples.append((NOW - offset * DAY_MS, mid * 1.01, mid * 0.99))
        store.save_samples(self.db, "TEST_ITEM", "hypixel", samples)

    def has(self, item, text):
        return any(text in note for note in item.warnings)

    def test_a_calm_market_has_no_market_warnings(self):
        self.add_history([100.0] * 10)
        item = self.build(book([(101.0, 500, 3)], [(99.0, 500, 3)]))
        self.assertEqual(item.flags, [])
        self.assertEqual(item.data_notes,
                         ["No 5-minute history, so competition and risk figures are missing."])

    def test_spike_and_dip(self):
        self.add_history([100.0] * 10)
        self.assertTrue(self.has(self.build(book([(112.0, 500, 1)], [(110.0, 500, 1)])), "Price spike"))
        self.assertTrue(self.has(self.build(book([(91.0, 500, 1)], [(89.0, 500, 1)])), "Price dip"))
        # A small move is not flagged even when the item is usually very calm.
        self.assertFalse(self.has(self.build(book([(103.0, 500, 1)], [(101.0, 500, 1)])), "Price"))

    def test_thin_top_of_the_book(self):
        # Ten minutes of flow is about 1.7 units, which eats the single cheap offer.
        item = self.build(book([(100.0, 1, 1), (150.0, 500, 4)], [(90.0, 500, 2)]))
        self.assertEqual(item.realistic_ask, 150.0)
        self.assertTrue(self.has(item, "Thin top of the sell side"))
        self.assertFalse(self.has(item, "Thin top of the buy side"))

    def test_one_price_step_is_not_a_thin_top(self):
        item = self.build(book([(3.3, 500, 1)], [(1.1, 1, 1), (1.0, 500, 3)]))
        self.assertEqual(item.realistic_bid, 1.0)
        self.assertFalse(self.has(item, "Thin top"))

    def test_unprofitable_and_one_sided_books(self):
        self.assertTrue(self.has(self.build(book([(100.0, 10, 1)], [(99.9, 10, 1)])), "loses money"))
        self.assertTrue(self.has(self.build(book([], [(99.0, 10, 1)])), "No sell offers"))
        self.assertTrue(self.has(self.build(book([(101.0, 10, 1)], [])), "No buy orders"))

    def test_size_limits(self):
        settings = Settings(max_units_per_buy_order=10, order_slots=2, sell_offer_cap_coins=1000)
        item = self.build(book([(101.0, 100, 1)], [(99.0, 100, 1)]), quantity=30, settings=settings)
        self.assertEqual(item.buy_orders, 3)
        self.assertTrue(self.has(item, "Needs 3 buy orders of up to 10 units, more than your 2 order slots"))
        self.assertTrue(self.has(item, "limit on coins in sell offers"))
        self.assertFalse(self.has(item, "Visible"))
        item = self.build(book([(101.0, 5, 1)], [(99.0, 5, 1)]), quantity=30)
        self.assertTrue(self.has(item, "Visible sell offers hold only 5 units"))
        self.assertTrue(self.has(item, "Visible buy orders absorb only 5 of 30"))

    def test_stale_prices(self):
        item_book = book([(101.0, 10, 1)], [(99.0, 10, 1)])
        self.assertTrue(self.has(self.build(item_book, now_ms=NOW + 5 * 3600 * 1000), "Prices are 5.0 h old"))
        self.assertFalse(self.has(self.build(item_book, live=True, now_ms=NOW + 5 * 3600 * 1000), "old"))


if __name__ == "__main__":
    unittest.main()
