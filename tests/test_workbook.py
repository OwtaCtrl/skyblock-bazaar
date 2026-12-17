import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from openpyxl import load_workbook

from skyblock import cli, collect, history, hypixel, lists, skytrack, store, update, workbook
from skyblock.settings import FIELDS, Settings
from support import FakeNet, load

TABS = ["Today", "Flip", "Make", "Item", "Settings", "Market", "History", "Recipes", "About"]


def rows(sheet):
    return [row for row in sheet.iter_rows(values_only=True) if any(v is not None for v in row)]


def settings_values(book):
    """{key: value} and the watched list, read the way update reads them."""
    values, watched, in_watch = {}, [], False
    for row in book["Settings"].iter_rows(values_only=True):
        if in_watch:
            if row[0]:
                watched.append(row[0])
        elif row[3] == workbook.WATCH_KEY:
            in_watch = True
        elif row[3] in FIELDS:
            values[row[3]] = row[1]
    return values, watched


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "Skyblock.xlsx"
        self.db = store.connect(":memory:")
        self.net = FakeNet()
        self.net.json[skytrack.url("PERFECT_RUBY_GEM")] = load("skytrack/enchanted-diamond.json")
        self.now = load("hypixel_bazaar.json")["lastUpdated"] + 60_000
        self.log = []

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def update(self, **options):
        options.setdefault("now_ms", self.now)
        return update.run(self.db, self.path, log=self.log.append,
                          fetch_json=self.net.fetch_json, fetch_bytes=self.net.fetch_bytes,
                          sleep=lambda seconds: None, **options)

    def edit(self, change):
        """Change the workbook the way a user would in LibreOffice, then save it."""
        book = load_workbook(self.path)
        change(book)
        book.save(self.path)

    def test_first_build(self):
        results = self.update()
        self.assertEqual([r.source for r in results][:4], ["Bazaar", "Mayor", "Items", "Recipes"])
        book = load_workbook(self.path)
        self.assertEqual(book.sheetnames, TABS)
        self.assertEqual(book.active.title, "Today")

        values, watched = settings_values(book)
        self.assertEqual(values, {key: getattr(Settings(), key) for key in FIELDS})
        self.assertEqual(len(watched), 12)

        market = rows(book["Market"])
        self.assertEqual(market[0][:4], ("Product ID", "Name", "Lowest offer", "Highest order"))
        self.assertEqual(len(market) - 1, 17)  # every product in the fixture
        names = [row[1] for row in market[1:]]
        self.assertEqual(names, sorted(names, key=str.lower))
        self.assertGreater(len(rows(book["Recipes"])), 1)
        self.assertEqual(len(rows(book["About"])) - 3,
                         5 + sum(len(spec.columns) for spec in lists.SPECS.values()) + 2
                         + len(workbook.MARKET_COLUMNS) + len(workbook.HISTORY_COLUMNS)
                         + len(workbook.RECIPE_COLUMNS))

        make = [row[0] for row in rows(book["Make"])]
        for text in ("Forge", "Material routes", "Crafting and book combining",
                     "Forge recipes that can't be priced", "Forge Perfect Ruby Gemstone",
                     "Forge Divan's Drill"):
            self.assertIn(text, make)
        self.assertTrue(book["Make"].column_dimensions["K"].hidden)   # details start collapsed
        flips = [row[0] for row in rows(book["Flip"])]
        self.assertIn("Active flips", flips)
        self.assertIn("Patient flips", flips)

        today = "\n".join(str(row[0]) for row in rows(book["Today"]))
        for text in ("Top active flips", "Top patient flips", "Top forge",
                     "Top crafting and book combining"):
            self.assertIn(text, today)
        self.assertIn("Cole", today)
        self.assertIn("A Perfect gemstone takes 10h 30m", today)
        # Only the two Ruby gems of the default list are in the fixture.
        self.assertIn("Watched items: No Bazaar product matches 'PERFECT_JADE_GEM'", today)
        self.assertIn("Perfect Ruby Gemstone", today)
        self.assertEqual(self.net.count(skytrack.url("PERFECT_RUBY_GEM")), 1)
        self.assertFalse(update.backup_path(self.path).exists())
        self.assertTrue(any(line.startswith("Workbook:") for line in self.log))

    def test_settings_and_item_survive_a_rebuild(self):
        self.update()

        def change(book):
            sheet = book["Settings"]
            for row in sheet.iter_rows():
                key = row[3].value
                if key == "quick_forge":
                    row[1].value = 0.2
                if key == "order_slots":
                    row[1].value = "lots"
                if key == workbook.WATCH_KEY:
                    start = row[0].row + 1
            for offset in range(20):
                sheet.cell(start + offset, 1).value = None
            sheet.cell(start, 1).value = "enchanted diamond"
            sheet.cell(start + 3, 1).value = "no such item"   # a gap in the list is fine
            book["Item"]["B3"] = "Booster Cookie"
            book["Item"]["B4"] = 5
        self.edit(change)

        self.update(now_ms=self.now + 60_000)
        book = load_workbook(self.path)
        values, watched = settings_values(book)
        self.assertEqual(values["quick_forge"], 0.2)
        self.assertEqual(values["order_slots"], "lots")   # kept as typed, so it can be fixed
        self.assertEqual(watched, ["enchanted diamond", "no such item"])
        self.assertEqual((book["Item"]["B3"].value, book["Item"]["B4"].value), ("Booster Cookie", 5))

        today = "\n".join(str(row[0]) for row in rows(book["Today"]))
        self.assertIn("Order slots is 'lots'", today)
        self.assertIn("No Bazaar product matches 'no such item'", today)
        self.assertIn("Quick Forge 20%", today)
        self.assertEqual(self.net.count(skytrack.url("ENCHANTED_DIAMOND")), 1)

        found = {row[0]: row[1] for row in book["Settings"].iter_rows(values_only=True)
                 if row[0] in ("enchanted diamond", "no such item")}
        self.assertEqual(found, {"enchanted diamond": "Enchanted Diamond",
                                 "no such item": "Not on the Bazaar"})

    def test_the_previous_workbook_is_kept(self):
        self.update()
        first = self.path.read_bytes()
        self.update(now_ms=self.now + 60_000)
        self.assertEqual(update.backup_path(self.path).read_bytes(), first)
        self.assertEqual(update.backup_path(self.path).name, "Skyblock (previous).xlsx")
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()),
                         ["Skyblock (previous).xlsx", "Skyblock.xlsx"])

    def test_an_open_workbook_is_left_alone(self):
        self.update()
        before = self.path.read_bytes()
        calls = len(self.net.calls)
        for lock in (f".~lock.{self.path.name}#", f"~${self.path.name}"):
            lock_file = self.path.with_name(lock)
            lock_file.write_text("someone")
            with self.assertRaises(update.WorkbookLocked) as raised:
                self.update()
            self.assertIn("is open", str(raised.exception))
            self.assertIn(str(lock_file), str(raised.exception))
            lock_file.unlink()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(len(self.net.calls), calls)  # refused before fetching anything

    def test_a_workbook_locked_by_windows_is_left_alone(self):
        self.update()
        before = self.path.read_bytes()
        with mock.patch("skyblock.update.os.replace", side_effect=PermissionError("in use")):
            with self.assertRaises(update.WorkbookLocked):
                self.update()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(self.path.with_name("Skyblock.writing.xlsx").exists())

    def test_an_unreadable_workbook_is_not_overwritten(self):
        self.path.write_bytes(b"not a workbook")
        with self.assertRaises(RuntimeError) as raised:
            self.update()
        self.assertIn("Couldn't read your Settings", str(raised.exception))
        self.assertEqual(self.path.read_bytes(), b"not a workbook")

    def test_check_uses_the_saved_settings(self):
        self.assertEqual(update.saved_settings(self.path), (Settings(), []))  # no workbook yet
        self.update()

        def change(book):
            for row in book["Settings"].iter_rows():
                if row[3].value == "quick_forge":
                    row[1].value = 0.2
                if row[3].value == "order_slots":
                    row[1].value = "lots"
        self.edit(change)
        values, notes = update.saved_settings(self.path)
        self.assertEqual((values.quick_forge, values.order_slots), (0.2, 21))
        self.assertEqual(len(notes), 1)

        self.path.write_bytes(b"damaged")
        values, notes = update.saved_settings(self.path)
        self.assertEqual(values, Settings())
        self.assertIn("Using the defaults", notes[0])

    def test_offline_without_prices(self):
        with self.assertRaises(RuntimeError):
            self.update(offline=True)
        self.assertEqual(self.net.calls, [])

    def test_offline_rebuild_makes_no_requests(self):
        self.update()
        calls = len(self.net.calls)
        self.assertEqual(self.update(offline=True), [])
        self.assertEqual(len(self.net.calls), calls)
        today = load_workbook(self.path)["Today"]
        self.assertIn("Not fetched this run", [row[3] for row in rows(today)])

    def test_failed_bazaar_still_builds_from_stored_prices(self):
        self.update()
        self.net.failures[hypixel.BAZAAR_URL] = OSError("offline")
        results = self.update(now_ms=self.now + 60_000)
        self.assertFalse(results[0].ok)
        today = "\n".join(str(row[0]) for row in rows(load_workbook(self.path)["Today"]))
        self.assertIn("Bazaar failed: offline", today)


class FormulaTest(unittest.TestCase):
    """The Item tab's formulas must point at the columns their labels promise."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        path = Path(cls.folder.name) / "Skyblock.xlsx"
        db = store.connect(":memory:")
        net = FakeNet()
        now = load("hypixel_bazaar.json")["lastUpdated"] + 60_000
        update.run(db, path, now_ms=now, log=lambda line: None, fetch_json=net.fetch_json,
                   fetch_bytes=net.fetch_bytes, sleep=lambda seconds: None)
        cls.book = load_workbook(path)
        cls.snapshot_day = history.utc_day(load("hypixel_bazaar.json")["lastUpdated"])
        db.close()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def item_formula(self, label):
        for row in self.book["Item"].iter_rows():
            if row[0].value == label:
                return row[1].value
        self.fail(f"no row labelled {label}")

    def header(self, sheet, letter):
        return self.book[sheet][f"{letter}1"].value

    def test_lookups_read_the_matching_market_column(self):
        expected = {"Lowest sell offer": "Lowest offer", "Highest buy order": "Highest order",
                    "7-day offer": "7-day offer", "vs 3-day": "vs 3-day",
                    "Instant sells per hour": "Instant sells/h",
                    "Buy orders within 1%": "Orders within 1%",
                    "Profit per unit": "Flip profit", "Forge hours for you": "Forge hours",
                    "Market": "Warnings", "Product ID": "Product ID"}
        last = self.book["Market"].max_row
        for label, header in expected.items():
            formula = self.item_formula(label)
            letters = set(re.findall(r"Market!\$([A-Z]+)\$2:\$\1\$(\d+)", formula))
            self.assertEqual(len(letters), 1, formula)
            letter, end = letters.pop()
            self.assertEqual(self.header("Market", letter), header, label)
            self.assertEqual(int(end), last, label)

    def test_the_item_is_found_by_name_or_id(self):
        formula = self.book["Item"]["B6"].value
        columns = re.findall(r"MATCH\(\$B\$3,Market!\$([A-Z]+)\$2", formula)
        self.assertEqual([self.header("Market", c) for c in columns], ["Name", "Product ID"])

    def test_buy_orders_needed_reads_the_setting(self):
        reference = re.search(r"Settings!\$B\$(\d+)", self.item_formula("Buy orders needed"))
        row = int(reference.group(1))
        self.assertEqual(self.book["Settings"].cell(row, 4).value, "max_units_per_buy_order")

    def test_chart_keys_match_the_history_tab(self):
        item, history_sheet = self.book["Item"], self.book["History"]
        self.assertEqual([self.header("History", c) for c in "DEH"],
                         ["Offer", "Order", "Lookup key"])
        serials = [item.cell(row, 5).value for row in range(10, 40)]
        self.assertEqual(serials[-1], workbook.serial(self.snapshot_day))
        self.assertEqual(serials, list(range(serials[0], serials[0] + 30)))
        for row in history_sheet.iter_rows(min_row=2, values_only=True):
            product, day, key = row[0], row[2], row[7]
            self.assertEqual(key, f"{product}|{workbook.serial(day.date())}")
        self.assertIn('MATCH($B$7&"|"&E10,History!$H$2:$H$', item["G10"].value)
        self.assertEqual(len(item._charts), 1)

    def test_serial_numbers_match_spreadsheet_dates(self):
        from datetime import date
        self.assertEqual(workbook.serial(date(1900, 3, 1)), 61)
        self.assertEqual(workbook.serial(date(2026, 12, 17)), 46373)


class CommandTest(unittest.TestCase):
    def test_update_from_the_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "test.sqlite3"
            path = Path(folder) / "Skyblock.xlsx"
            with contextlib.closing(store.connect(database)) as db:
                net = FakeNet()
                collect.collect(db, fetch_json=net.fetch_json, fetch_bytes=net.fetch_bytes,
                                sleep=lambda seconds: None)
            output = io.StringIO()
            with mock.patch("skyblock.update.open_file") as opened, \
                    contextlib.redirect_stdout(output):
                code = cli.main(["--db", str(database), "update", "--offline",
                                 "--workbook", str(path)])
            self.assertEqual(code, 0)
            opened.assert_called_once_with(path)

            # Online: Skytrack doesn't track the Ruby gems on the default watch list, which
            # shows on Today but doesn't fail the run. A failed Bazaar fetch does.
            net = FakeNet()
            with mock.patch("skyblock.http.fetch_json", net.fetch_json), \
                    mock.patch("skyblock.http.fetch_bytes", net.fetch_bytes), \
                    mock.patch("skyblock.update.time.sleep"), \
                    mock.patch("skyblock.update.open_file"), contextlib.redirect_stdout(output):
                self.assertEqual(cli.main(["--db", str(database), "update", "--workbook",
                                           str(path)]), 0)
                net.failures[hypixel.BAZAAR_URL] = OSError("offline")
                self.assertEqual(cli.main(["--db", str(database), "update", "--workbook",
                                           str(path)]), 1)
            self.assertIn("Skytrack doesn't track", output.getvalue())
            self.assertIn(hypixel.BAZAAR_URL, net.calls)  # the fake network, not the real one
            self.assertIn("Workbook:", output.getvalue())

            path.with_name(f".~lock.{path.name}#").write_text("")
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                code = cli.main(["--db", str(database), "update", "--offline", "--no-open",
                                 "--workbook", str(path)])
            self.assertEqual(code, 1)
            self.assertIn("is open", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
