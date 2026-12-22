import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skyblock import cli, collect, hypixel, neu, skytrack, store
from support import FAKE_SHA, FakeNet, load

HOUR_MS = 3600 * 1000


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.net = FakeNet()
        self.now = load("hypixel_bazaar.json")["lastUpdated"] + 60_000
        self.pauses = []

    def tearDown(self):
        self.db.close()

    def run_collect(self, hours_later=0, **options):
        return collect.collect(self.db, now_ms=self.now + hours_later * HOUR_MS,
                               fetch_json=self.net.fetch_json, fetch_bytes=self.net.fetch_bytes,
                               sleep=self.pauses.append, **options)

    def messages(self, results):
        return {result.source: (result.ok, result.message) for result in results}

    def test_first_run_fills_every_table(self):
        results = self.run_collect(skytrack_items=["enchanted_diamond"])
        self.assertTrue(all(result.ok for result in results), self.messages(results))
        self.assertEqual([result.source for result in results],
                         ["Bazaar", "Mayor", "Items", "Recipes", "Skytrack ENCHANTED_DIAMOND"])
        for table in ("snapshots", "book_summary", "book_levels", "items", "recipes", "mayors"):
            self.assertGreater(self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)
        sources = dict(self.db.execute(
            "SELECT source, COUNT(DISTINCT product_id) FROM price_samples GROUP BY source"))
        self.assertEqual(sources["skytrack"], 1)
        self.assertIn(FAKE_SHA[:7], self.messages(results)["Recipes"][1])

    def test_a_second_run_only_refetches_prices_and_mayor(self):
        self.run_collect(skytrack_items=["ENCHANTED_DIAMOND"])
        self.net.calls.clear()
        results = self.messages(self.run_collect(hours_later=1, skytrack_items=["ENCHANTED_DIAMOND"]))
        self.assertIn("already stored", results["Bazaar"][1])
        for source in ("Items", "Recipes", "Skytrack ENCHANTED_DIAMOND"):
            self.assertTrue(results[source][1].startswith("Up to date"), results[source])
        self.assertEqual(sorted(self.net.calls), sorted([hypixel.BAZAAR_URL, hypixel.ELECTION_URL]))

    def test_unchanged_recipes_are_not_downloaded_again(self):
        self.run_collect()
        results = self.messages(self.run_collect(hours_later=21))
        self.assertEqual(results["Recipes"], (True, f"Unchanged at NEU commit {FAKE_SHA[:7]}"))
        self.assertEqual(self.net.count(neu.ZIP_URL.format(sha=FAKE_SHA)), 1)
        self.assertEqual(self.net.count(hypixel.ITEMS_URL), 2)

    def test_force_refetches_everything(self):
        self.run_collect()
        self.run_collect(hours_later=1, force=True)
        self.assertEqual(self.net.count(neu.ZIP_URL.format(sha=FAKE_SHA)), 2)
        self.assertEqual(self.net.count(hypixel.ITEMS_URL), 2)

    def test_failures_stay_within_their_source(self):
        self.net.failures[hypixel.ELECTION_URL] = OSError("connection reset")
        results = self.messages(self.run_collect(skytrack_items=["NOT_AN_ITEM", "ENCHANTED_DIAMOND"]))
        self.assertEqual(results["Mayor"], (False, "connection reset"))
        self.assertEqual(results["Skytrack NOT_AN_ITEM"], (False, "Skytrack doesn't track this item"))
        for source in ("Bazaar", "Items", "Recipes", "Skytrack ENCHANTED_DIAMOND"):
            self.assertTrue(results[source][0], results[source])
        self.assertEqual(self.pauses, [collect.SKYTRACK_PAUSE_S])  # between the two Skytrack requests

    def test_skytrack_items_are_deduplicated(self):
        results = self.run_collect(skytrack_items=["enchanted_diamond", "ENCHANTED_DIAMOND "])
        self.assertEqual(self.net.count(skytrack.url("ENCHANTED_DIAMOND")), 1)
        self.assertEqual(len(results), 5)


class CliTest(unittest.TestCase):
    def run_cli(self, *args, net=None):
        output = io.StringIO()
        real_collect = collect.collect
        net = net or FakeNet()

        def offline_collect(db, **options):
            return real_collect(db, fetch_json=net.fetch_json, fetch_bytes=net.fetch_bytes,
                                sleep=lambda seconds: None, **options)

        with mock.patch.object(cli.collector, "collect", offline_collect), \
                contextlib.redirect_stdout(output):
            code = cli.main(["--db", str(self.path), *args])
        return code, output.getvalue()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "test.sqlite3"

    def tearDown(self):
        self.folder.cleanup()

    def test_collect_then_status(self):
        code, output = self.run_cli("collect", "--skytrack", "ENCHANTED_DIAMOND")
        self.assertEqual(code, 0, output)
        self.assertIn("Saved snapshot", output)
        code, output = self.run_cli("status")
        self.assertEqual(code, 0)
        for text in ("Bazaar snapshots: 1", "Price history (skytrack)", "Recipes:", "Mayor:"):
            self.assertIn(text, output)

    def test_collect_fetches_history_for_watched_items_in_a_settings_file(self):
        settings_file = Path(self.folder.name) / "settings.toml"
        settings_file.write_text('watched_items = ["enchanted diamond", "NO_SUCH_ITEM"]\n')
        net = FakeNet()
        code, output = self.run_cli("collect", "--settings", str(settings_file), net=net)
        self.assertEqual(code, 0, output)
        self.assertEqual(net.count(skytrack.url("ENCHANTED_DIAMOND")), 1)
        self.assertIn("Skytrack ENCHANTED_DIAMOND", output)
        self.assertIn("Warning: Watched items:", output)
        self.assertIn("NO_SUCH_ITEM", output)

    def test_collect_fails_without_fresh_prices(self):
        net = FakeNet()
        net.failures[hypixel.BAZAAR_URL] = OSError("offline")
        code, output = self.run_cli("collect", net=net)
        self.assertEqual(code, 1)
        self.assertIn("FAILED: offline", output)


if __name__ == "__main__":
    unittest.main()
