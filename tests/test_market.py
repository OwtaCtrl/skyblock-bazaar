import unittest

from skyblock import hypixel, market, store
from support import load


class MarketTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.snapshot = hypixel.parse_bazaar(load("hypixel_bazaar.json"))
        store.save_snapshot(self.db, self.snapshot, fetched_ms=1)
        _, items = hypixel.parse_items(load("hypixel_items.json"))
        store.replace_items(self.db, items)
        self.products = [summary["product_id"] for summary in self.snapshot.summaries]

    def tearDown(self):
        self.db.close()

    def test_stored_and_live_books_match(self):
        for product in ("ENCHANTED_DIAMOND", "SLIMERALD", "ENCHANTMENT_CAYENNE_1"):
            with self.subTest(product):
                self.assertEqual(market.stored_book(self.db, product),
                                 market.snapshot_book(self.snapshot, product))
        self.assertIsNone(market.stored_book(self.db, "NOT_A_PRODUCT"))
        self.assertIsNone(market.snapshot_book(self.snapshot, "NOT_A_PRODUCT"))

    def test_samples_from_all_sources_one_per_moment(self):
        moment = self.snapshot.snapshot_ms
        store.save_samples(self.db, "ENCHANTED_DIAMOND", "skytrack",
                           [(moment - 300_000, 5.0, 4.0), (moment, 6.0, 5.0)])
        rows = market.samples(self.db, "ENCHANTED_DIAMOND")
        self.assertEqual([row[0] for row in rows], [moment - 300_000, moment])
        self.assertEqual(len(market.samples(self.db, "ENCHANTED_DIAMOND", source="skytrack")), 2)
        self.assertEqual(len(market.samples(self.db, "ENCHANTED_DIAMOND", since_ms=moment)), 1)

    def test_resolve(self):
        resolve = lambda text: market.resolve(self.db, text, self.products)  # noqa: E731
        self.assertEqual(resolve("PERFECT_RUBY_GEM"), "PERFECT_RUBY_GEM")
        self.assertEqual(resolve(" perfect ruby gem "), "PERFECT_RUBY_GEM")
        self.assertEqual(resolve("Perfect Ruby Gemstone"), "PERFECT_RUBY_GEM")
        self.assertEqual(resolve("powder coating"), "DIVAN_POWDER_COATING")
        self.assertEqual(resolve("ink sack:3"), "INK_SACK:3")
        with self.assertRaisesRegex(market.UnknownProduct, "several products"):
            resolve("ruby")
        with self.assertRaisesRegex(market.UnknownProduct, "No Bazaar product"):
            resolve("hyperion")

    def test_mayor_perks(self):
        self.assertEqual(market.mayor_perks(self.db), [])
        election = hypixel.parse_election(load("hypixel_election.json"))
        store.save_mayor(self.db, 1, election)
        self.assertEqual(market.mayor_perks(self.db), election["perks"])


if __name__ == "__main__":
    unittest.main()
