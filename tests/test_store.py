import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from skyblock import hypixel, store
from support import load

DAY_MS = 24 * 3600 * 1000


def count(db, table):
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.payload = load("hypixel_bazaar.json")
        self.snapshot = hypixel.parse_bazaar(self.payload)

    def tearDown(self):
        self.db.close()

    def snapshot_at(self, offset_ms):
        payload = copy.deepcopy(self.payload)
        payload["lastUpdated"] += offset_ms
        return hypixel.parse_bazaar(payload)

    def test_snapshot_is_stored_once(self):
        self.assertTrue(store.save_snapshot(self.db, self.snapshot, fetched_ms=1))
        self.assertFalse(store.save_snapshot(self.db, self.snapshot, fetched_ms=2))
        self.assertEqual(count(self.db, "snapshots"), 1)
        self.assertEqual(count(self.db, "book_summary"), len(self.snapshot.summaries))
        self.assertEqual(count(self.db, "book_levels"), len(self.snapshot.levels))
        self.assertEqual(count(self.db, "price_samples"), len(self.snapshot.samples))

    def test_stored_summary_matches_the_parsed_one(self):
        store.save_snapshot(self.db, self.snapshot, fetched_ms=1)
        row = self.db.execute("SELECT * FROM book_summary WHERE product_id = 'ENCHANTED_DIAMOND'"
                              ).fetchone()
        parsed = next(summary for summary in self.snapshot.summaries
                      if summary["product_id"] == "ENCHANTED_DIAMOND")
        self.assertEqual({key: row[key] for key in parsed}, parsed)

    def test_depth_is_kept_for_14_days_but_summaries_stay(self):
        old = self.snapshot_at(-15 * DAY_MS)
        last_week = self.snapshot_at(-8 * DAY_MS)
        recent = self.snapshot_at(-1 * DAY_MS)
        for snapshot in (old, last_week, recent, self.snapshot):
            store.save_snapshot(self.db, snapshot, fetched_ms=1)
        deleted = store.prune_depth(self.db)
        self.assertEqual(deleted, len(old.levels))
        kept = {row[0] for row in self.db.execute("SELECT DISTINCT snapshot_ms FROM book_levels")}
        self.assertEqual(kept, {last_week.snapshot_ms, recent.snapshot_ms, self.snapshot.snapshot_ms})
        self.assertEqual(count(self.db, "book_summary"), 4 * len(self.snapshot.summaries))

    def test_samples_are_added_once(self):
        samples = [(1000, 5.0, 4.0), (2000, None, 4.1)]
        self.assertEqual(store.save_samples(self.db, "X", "skytrack", samples), 2)
        self.assertEqual(store.save_samples(self.db, "X", "skytrack", samples + [(3000, 6.0, 5.0)]), 1)

    def test_recipes_are_replaced_with_their_inputs(self):
        recipe = {"output_id": "A", "kind": "forge", "output_count": 1, "duration_s": 60,
                  "requirement": None, "inputs": {"B": 2, "SKYBLOCK_COIN": 1000}}
        store.replace_recipes(self.db, [recipe, {**recipe, "output_id": "C"}])
        store.replace_recipes(self.db, [recipe])
        self.assertEqual(count(self.db, "recipes"), 1)
        self.assertEqual(count(self.db, "recipe_inputs"), 2)  # the old inputs went with their recipes

    def test_items_mayor_and_source_state(self):
        _, items = hypixel.parse_items(load("hypixel_items.json"))
        store.replace_items(self.db, items)
        store.replace_items(self.db, items)
        self.assertEqual(count(self.db, "items"), len(items))

        election = hypixel.parse_election(load("hypixel_election.json"))
        store.save_mayor(self.db, 5, election)
        row = self.db.execute("SELECT * FROM mayors").fetchone()
        self.assertEqual((row["mayor"], json.loads(row["perks"])), (election["mayor"], election["perks"]))

        self.assertIsNone(store.source_state(self.db, "neu"))
        store.set_source_state(self.db, "neu", 10, version="abc")
        store.set_source_state(self.db, "skytrack", 11, key="X")
        self.assertEqual(tuple(store.source_state(self.db, "neu")), ("abc", 10))
        self.assertEqual(tuple(store.source_state(self.db, "skytrack", "X")), (None, 11))


class ConnectTest(unittest.TestCase):
    def test_refuses_a_database_from_a_newer_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "future.sqlite3"
            with sqlite3.connect(path) as db:
                db.execute(f"PRAGMA user_version = {store.SCHEMA_VERSION + 1}")
            db.close()
            with self.assertRaises(RuntimeError):
                store.connect(path)

    def test_reconnecting_keeps_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data.sqlite3"
            db = store.connect(path)
            store.set_source_state(db, "items", 1)
            db.close()
            db = store.connect(path)
            self.assertIsNotNone(store.source_state(db, "items"))
            db.close()


if __name__ == "__main__":
    unittest.main()
