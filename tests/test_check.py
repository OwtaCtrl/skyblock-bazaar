import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skyblock import check, cli, collect, hypixel, market, skytrack, store
from support import FakeNet, load


def no_network(url):
    raise AssertionError(f"offline check made a request: {url}")


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.net = FakeNet()
        self.now = load("hypixel_bazaar.json")["lastUpdated"] + 60_000

    def tearDown(self):
        self.db.close()

    def run_check(self, text, quantity=1, **options):
        options.setdefault("fetch_json", self.net.fetch_json)
        return check.run(self.db, text, quantity, now_ms=self.now, **options)

    def test_live_check_by_name_fetches_history_but_stores_no_snapshot(self):
        item, notes = self.run_check("enchanted diamond", 64)
        self.assertEqual((item.product_id, item.live, item.quantity), ("ENCHANTED_DIAMOND", True, 64))
        self.assertEqual(notes, [])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 0)
        self.assertGreater(len(market.samples(self.db, "ENCHANTED_DIAMOND", source="skytrack")), 0)
        text = "\n".join(check.render(item))
        for section in ("Prices", "Market", "History", "Risk", "Flip at #1", "Competition"):
            self.assertIn(section, text)

    def test_an_item_skytrack_doesnt_track(self):
        item, notes = self.run_check("BOOSTER_COOKIE")
        self.assertEqual(notes, ["No 5-minute history from Skytrack: Skytrack doesn't track this item."])
        self.assertTrue(item.live)

    def test_offline_uses_stored_prices_without_requests(self):
        collect.collect(self.db, now_ms=self.now, fetch_json=self.net.fetch_json,
                        fetch_bytes=self.net.fetch_bytes, sleep=lambda seconds: None)
        item, notes = self.run_check("PERFECT_RUBY_GEM", 7, offline=True, fetch_json=no_network)
        self.assertFalse(item.live)
        self.assertEqual(item.name, "Perfect Ruby Gemstone")
        check.render(item)  # renders without history

    def test_failed_live_prices_fall_back_to_stored_ones(self):
        collect.collect(self.db, now_ms=self.now, fetch_json=self.net.fetch_json,
                        fetch_bytes=self.net.fetch_bytes, sleep=lambda seconds: None)
        self.net.failures[hypixel.BAZAAR_URL] = OSError("offline")
        item, notes = self.run_check("SLIMERALD")
        self.assertFalse(item.live)
        self.assertTrue(notes[0].startswith("Live prices failed"))
        check.render(item)  # renders with a missing side

    def test_quantities_beyond_the_visible_book_are_called_out(self):
        item, _ = self.run_check("ROUGH_JADE_GEM", 17_920_000)
        text = "\n".join(check.render(item))
        self.assertIn(f"Only {item.buy_now.units:,} units are visible. They cost", text)
        item, _ = self.run_check("DIVAN_POWDER_COATING", 1)
        self.assertIn("1 unit cost", "\n".join(check.render(item)))

    def test_unknown_or_missing_data(self):
        with self.assertRaises(market.UnknownProduct):
            self.run_check("no such thing")
        with self.assertRaisesRegex(market.UnknownProduct, "No stored prices"):
            self.run_check("SLIMERALD", offline=True, fetch_json=no_network)


class CheckCliTest(unittest.TestCase):
    def test_check_command(self):
        net = FakeNet()
        real_run = check.run

        def offline_run(db, text, quantity, offline=False, settings=None):
            return real_run(db, text, quantity, offline=offline, settings=settings,
                            fetch_json=net.fetch_json)

        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(cli.checker, "run", offline_run):
            path = str(Path(folder) / "test.sqlite3")
            no_workbook = ["--workbook", str(Path(folder) / "none.xlsx")]
            output, errors = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                code = cli.main(["--db", path, "check", "perfect", "ruby", "gem", "-q", "7",
                                 *no_workbook])
                missing = cli.main(["--db", path, "check", "ruby", *no_workbook])
        self.assertEqual(code, 0, errors.getvalue())
        # A fresh database has no item names yet, so the ID stands in for the name.
        self.assertIn("(PERFECT_RUBY_GEM), quantity 7", output.getvalue())
        self.assertIn("No price history before today yet.", output.getvalue())
        self.assertEqual(missing, 1)
        self.assertIn("several products", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
