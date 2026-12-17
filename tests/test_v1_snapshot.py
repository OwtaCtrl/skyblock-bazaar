"""Version 1: Bazaar snapshot parsing and daily storage in bazaar.py."""

import copy
import json
import sqlite3
import unittest
from pathlib import Path

from bazaar import SCHEMA, snapshot_rows, store_snapshot

FIXTURES = Path(__file__).with_name("fixtures")


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def by_product(rows):
    return {row[1]: row for row in rows}


class SnapshotRowsTest(unittest.TestCase):
    def setUp(self):
        self.payload = load("hypixel_bazaar.json")

    def test_one_row_per_product(self):
        day, rows = snapshot_rows(self.payload)
        self.assertEqual(len(rows), len(self.payload["products"]))
        self.assertEqual(len(day), 10)  # YYYY-MM-DD

    def test_best_prices_and_quantities_come_from_the_order_book(self):
        _, rows = snapshot_rows(self.payload)
        product = self.payload["products"]["ENCHANTED_DIAMOND"]
        # buy_summary lists sell offers (what you instant-buy from);
        # sell_summary lists buy orders (what you instant-sell into).
        best_ask = min(level["pricePerUnit"] for level in product["buy_summary"])
        best_bid = max(level["pricePerUnit"] for level in product["sell_summary"])
        ask_units = sum(level["amount"] for level in product["buy_summary"]
                        if level["pricePerUnit"] == best_ask)
        bid_units = sum(level["amount"] for level in product["sell_summary"]
                        if level["pricePerUnit"] == best_bid)
        row = by_product(rows)["ENCHANTED_DIAMOND"]
        self.assertEqual(row[3:7], (best_ask, best_bid, ask_units, bid_units))
        self.assertEqual(row[7], product["quick_status"]["buyMovingWeek"])
        self.assertEqual(row[8], product["quick_status"]["sellMovingWeek"])

    def test_missing_sides_are_null_with_zero_quantity(self):
        rows = by_product(snapshot_rows(self.payload)[1])
        self.assertEqual(rows["SLIMERALD"][4:7:2], (None, 0))          # no buy orders
        self.assertEqual(rows["SOLAR_PANEL"][3:6:2], (None, 0))        # no sell offers
        self.assertEqual(rows["ENCHANTMENT_CAYENNE_1"][3:7], (None, None, 0, 0))

    def test_rejects_unsuccessful_or_invalid_payloads(self):
        cases = {
            "unsuccessful": lambda p: p.update(success=False),
            "bad timestamp": lambda p: p.update(lastUpdated=-1),
            "zero price": lambda p: p["products"]["BOOSTER_COOKIE"]["buy_summary"][0]
                                     .update(pricePerUnit=0),
            "fractional amount": lambda p: p["products"]["BOOSTER_COOKIE"]["sell_summary"][0]
                                            .update(amount=1.5),
            "negative volume": lambda p: p["products"]["BOOSTER_COOKIE"]["quick_status"]
                                          .update(buyMovingWeek=-1),
        }
        for name, corrupt in cases.items():
            with self.subTest(name):
                payload = copy.deepcopy(self.payload)
                corrupt(payload)
                with self.assertRaises(ValueError):
                    snapshot_rows(payload)


class StoreSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(SCHEMA)
        self.payload = load("hypixel_bazaar.json")

    def tearDown(self):
        self.db.close()

    def rows_at(self, offset_ms, drop=()):
        payload = copy.deepcopy(self.payload)
        payload["lastUpdated"] += offset_ms
        for product in drop:
            del payload["products"][product]
        return snapshot_rows(payload)

    def stored(self):
        return self.db.execute(
            "SELECT day_utc, COUNT(*), MAX(snapshot_ms) FROM bazaar_daily GROUP BY day_utc"
        ).fetchall()

    def test_first_snapshot_is_stored(self):
        day, rows = self.rows_at(0)
        self.assertTrue(store_snapshot(self.db, day, rows))
        self.assertEqual(self.stored(), [(day, len(rows), rows[0][2])])

    def test_same_or_older_snapshot_leaves_the_day_unchanged(self):
        day, rows = self.rows_at(0)
        store_snapshot(self.db, day, rows)
        self.assertFalse(store_snapshot(self.db, day, rows))
        older_day, older = self.rows_at(-1000)
        if older_day == day:
            self.assertFalse(store_snapshot(self.db, older_day, older))
        self.assertEqual(self.stored(), [(day, len(rows), rows[0][2])])

    def test_newer_snapshot_replaces_the_whole_day(self):
        day, rows = self.rows_at(-1000)
        store_snapshot(self.db, day, rows)
        newer_day, newer = self.rows_at(0, drop=["SOLAR_PANEL"])
        if newer_day != day:
            self.skipTest("fixture timestamp sits on a UTC midnight boundary")
        self.assertTrue(store_snapshot(self.db, newer_day, newer))
        self.assertEqual(self.stored(), [(day, len(rows) - 1, newer[0][2])])

    def test_other_days_are_kept(self):
        day, rows = self.rows_at(0)
        store_snapshot(self.db, day, rows)
        next_day, next_rows = self.rows_at(86_400_000)
        self.assertTrue(store_snapshot(self.db, next_day, next_rows))
        self.assertEqual([entry[0] for entry in self.stored()], [day, next_day])


if __name__ == "__main__":
    unittest.main()
