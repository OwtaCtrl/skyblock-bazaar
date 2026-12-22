import contextlib
import gzip
import io
import json
import math
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from openpyxl import load_workbook

from skyblock import cli, lists, store, update, website, workbook
from support import FakeNet, load

ROOT = Path(__file__).resolve().parent.parent
JS_TESTS = sorted((ROOT / "tests" / "js").glob("*.test.mjs"))
PASSWORD = "a test password"


def find_node():
    found = shutil.which("node") or next(
        (path for path in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(path).exists()),
        None)
    return found


NODE = find_node()


def fixture_reports():
    """The fixture's report as the job builds it, and the same without Quick Forge."""
    db, now = fixture_db()
    report = update.build_report(db, workbook.Inputs(), [], now)
    without = update.build_report(db, workbook.Inputs(settings={"quick_forge": 0}), [], now)
    db.close()
    return report, without


def fixture_db():
    db = store.connect(":memory:")
    net = FakeNet()
    now = load("hypixel_bazaar.json")["lastUpdated"] + 60_000
    with tempfile.TemporaryDirectory() as folder:
        update.run(db, Path(folder) / "Skyblock.xlsx", now_ms=now, log=lambda line: None,
                   fetch_json=net.fetch_json, fetch_bytes=net.fetch_bytes, sleep=lambda s: None)
    return db, now


class SealTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = website.derive_key(PASSWORD)

    def test_sealed_bytes_open_with_the_same_password(self):
        sealed = website.seal(self.key, b"figures")
        self.assertTrue(sealed.startswith(website.MAGIC))
        self.assertNotIn(b"figures", sealed)
        self.assertEqual(website.open_sealed(self.key, sealed), b"figures")

    def test_every_seal_uses_a_fresh_nonce(self):
        self.assertNotEqual(website.seal(self.key, b"x"), website.seal(self.key, b"x"))

    def test_a_wrong_password_or_changed_byte_is_refused(self):
        sealed = website.seal(self.key, b"figures")
        with self.assertRaisesRegex(website.SiteError, "wrong password"):
            website.open_sealed(website.derive_key("another password"), sealed)
        changed = bytearray(sealed)
        changed[len(website.MAGIC)] ^= 1   # the nonce
        with self.assertRaisesRegex(website.SiteError, "wrong password"):
            website.open_sealed(self.key, bytes(changed))
        with self.assertRaisesRegex(website.SiteError, "wrong password"):
            website.open_sealed(self.key, sealed[:-1])

    def test_a_missing_password_or_other_file_is_named(self):
        for password in (None, ""):
            with self.assertRaisesRegex(website.SiteError, website.PASSWORD_ENV):
                website.derive_key(password)
        with self.assertRaisesRegex(website.SiteError, "not an encrypted site file"):
            website.open_sealed(self.key, b"<!DOCTYPE html>")

    def test_values_are_made_json_safe(self):
        cleaned = website._clean({"a": [math.nan, math.inf, 1.5], 2: (date(2026, 12, 22), None)})
        self.assertEqual(cleaned, {"a": [None, None, 1.5], "2": ["2026-12-22", None]})


class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.without = fixture_reports()
        cls.data = website.export(cls.report)
        cls.switched = website.export(cls.report, cls.without)

    def test_the_export_is_strict_json(self):
        json.dumps(self.switched, allow_nan=False)
        self.assertEqual(self.data["version"], website.DATA_VERSION)

    def test_lists_have_every_row_with_seven_figures(self):
        for name, data in self.data["lists"].items():
            rows = getattr(self.report.plans, name)
            self.assertTrue(rows, f"the fixture has {name} rows")
            self.assertEqual(data["key"], name)
            self.assertEqual(len(data["columns"]), 7, name)
            self.assertEqual([row["action"] for row in data["rows"]], [r.action for r in rows])
            for exported, row in zip(data["rows"], rows):
                self.assertEqual(len(exported["values"]), 7, name)
                self.assertEqual(len(exported["details"]), len(data["detail_columns"]), name)
                # The page scales the first figure when capital caps it: it must be the rank.
                self.assertEqual(exported["values"][0], exported["rank"], name)
                self.assertEqual((exported["min_capital"], exported["hour_capital"]),
                                 lists.capital_needs(name, row), name)

    def test_capital_needs_follow_each_strategy(self):
        plans = self.report.plans
        active, patient = plans.active[0], plans.patient[0]
        self.assertEqual(lists.capital_needs("active", active),
                         (active.details["Buy order"], active.capital))   # one unit; an hour
        self.assertEqual(lists.capital_needs("patient", patient), (patient.capital, None))
        craft = plans.craft[0]
        self.assertAlmostEqual(lists.capital_needs("craft", craft)[1], craft.capital * craft.flow)
        self.assertEqual(lists.capital_needs("forge", plans.forge[0]), (plans.forge[0].capital, None))

    def test_the_quick_forge_switch_has_the_forge_figures_without_it(self):
        self.assertIsNone(self.data["without_quick_forge"])
        off = self.switched["without_quick_forge"]
        self.assertEqual(self.switched["lists"], self.data["lists"], "the main lists keep it")
        on_rows = {row["product_id"]: row for row in self.data["lists"]["forge"]["rows"]}
        self.assertEqual(sorted(row["action"] for row in off["forge"]["rows"]),
                         sorted(row["action"] for row in on_rows.values()), "the same recipes")
        for row in off["forge"]["rows"]:
            self.assertLess(row["rank"], on_rows[row["product_id"]]["rank"])   # slower jobs
        hours_on = {p.product_id: p.forge_hours for p in self.report.profiles if p.forge_hours}
        self.assertEqual(set(off["forge_hours"]), set(hours_on))
        for product, hours in off["forge_hours"].items():
            self.assertAlmostEqual(hours * (1 - self.report.settings.quick_forge), hours_on[product])
        self.assertEqual(off["mayor"]["quick_forge"], 0)
        self.assertGreater(off["mayor"]["perfect_hours"], self.data["mayor"]["perfect_hours"])

    def test_routes_cover_every_forge_row(self):
        forge = {row["product_id"] for row in self.data["lists"]["forge"]["rows"]}
        products = {route["product_id"] for route in self.data["routes"]["rows"]}
        self.assertTrue(products)
        self.assertLessEqual(products, forge)
        self.assertEqual(len(self.data["routes"]["rows"][0]["values"]), len(lists.ROUTE_COLUMNS))

    def test_market_rows_match_the_columns(self):
        market = self.data["market"]
        self.assertEqual([c["header"] for c in market["columns"]],
                         [c.header for c in workbook.MARKET_COLUMNS])
        self.assertEqual(len(market["rows"]), len(self.report.profiles))
        self.assertTrue(all(len(row) == len(market["columns"]) for row in market["rows"]))

    def test_item_layout_reads_market_columns_and_earlier_lines(self):
        headers = {c["header"] for c in self.data["market"]["columns"]}
        seen = set()
        for section in self.data["item_layout"]:
            for line in section["lines"]:
                source = line["source"]
                if isinstance(source, str):
                    self.assertIn(source, headers, line["name"])
                elif source[0] in ("per", "times"):
                    self.assertIn(source[1], seen, f"{line['name']} reads a later line")
                else:
                    self.assertEqual(source, ["orders"])
                seen.add(line["name"])

    def test_history_covers_the_window_and_known_items(self):
        history = self.data["history"]
        self.assertEqual(len(history["days"]), self.report.settings.volatility_days)
        products = {p.product_id for p in self.report.profiles}
        self.assertTrue(history["items"])
        for product, days in history["items"].items():
            self.assertIn(product, products)
            self.assertTrue(all(day in history["days"] for day, *_ in days))

    def test_the_default_item_is_a_watched_item_on_the_market(self):
        names = {row[1] for row in self.data["market"]["rows"]}
        self.assertIn(self.data["default_item"], names)


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.without = fixture_reports()
        cls.folder = tempfile.TemporaryDirectory()
        cls.out = Path(cls.folder.name) / "site"
        cls.sizes = website.build(cls.report, cls.out, PASSWORD, cls.without)
        cls.key = website.derive_key(PASSWORD)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_the_site_has_the_pages_and_two_encrypted_files(self):
        self.assertEqual(set(self.sizes), set(website.PAGES) | {"data.bin", "workbook.bin"})
        self.assertEqual({path.name for path in website.WEB.iterdir()}, set(website.PAGES),
                         "every file in skyblock/web is published")

    def test_the_encrypted_files_hold_the_export_and_the_workbook(self):
        data = website.read_data(self.key, (self.out / "data.bin").read_bytes())
        self.assertEqual(data, json.loads(json.dumps(website.export(self.report, self.without))))
        book = load_workbook(io.BytesIO(
            website.open_sealed(self.key, (self.out / "workbook.bin").read_bytes())))
        self.assertEqual(book.sheetnames[0], "Today")

    def test_nothing_readable_is_left_in_the_public_files(self):
        name = self.report.profiles[0].name.encode()
        for path in self.out.iterdir():
            content = path.read_bytes()
            self.assertNotIn(name, content, path.name)
            if path.suffix == ".bin":
                with self.assertRaises(OSError):
                    gzip.decompress(content)

    def test_pages_only_insert_text(self):
        for name in website.PAGES:
            text = (website.WEB / name).read_text(encoding="utf-8")
            for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
                self.assertNotIn(unsafe, text, name)

    @unittest.skipUnless(NODE, "Node.js is not installed")
    def test_the_browser_code_opens_what_python_sealed(self):
        def run(password):
            result = subprocess.run([NODE, str(ROOT / "tests" / "js" / "open_site.mjs"),
                                     str(self.out), password],
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        opened = run(PASSWORD)
        self.assertTrue(opened["ok"], opened)
        self.assertEqual(opened["built_ms"], self.report.built_ms)
        self.assertEqual(opened["market_rows"], len(self.report.profiles))
        self.assertEqual(opened["workbook_magic"], "PK")
        self.assertEqual(opened["chart_days"], self.report.settings.volatility_days)
        lines = dict(opened["item_lines"])
        profile = next(p for p in self.report.profiles if p.product_id == opened["item"])
        self.assertEqual(lines["ask"], profile.ask)
        self.assertEqual(lines["orders"], 1)
        self.assertAlmostEqual(lines["cost"], 3 * profile.bid)
        settings = self.report.settings
        for name in lists.SPECS:
            rows = getattr(self.report.plans, name)
            today, skipped = lists.today_selection(rows, settings.today_rows)
            self.assertEqual(opened["lists"][name], {
                "rows": [r.action for r in rows[:settings.list_rows]],
                "more": max(0, len(rows) - settings.list_rows),
                "today": [r.action for r in today], "skipped": skipped}, name)
        self.assertTrue(opened["without_quick_forge"])
        self.assertEqual(run("not the password"), {"ok": False, "wrong_key": True,
                                                   "message": "Wrong password, or the data is "
                                                              "damaged."})

    @unittest.skipUnless(NODE, "Node.js is not installed")
    def test_javascript_tests_pass(self):
        names = [row[1] for row in website.export(self.report)["market"]["rows"]]
        item = next(p for p in self.report.profiles
                    if sum(p.name.lower() in name.lower() for name in names) == 1)
        forge = next(p for p in self.report.profiles if p.forge_hours)
        (self.out / "expected.json").write_text(json.dumps({
            "snapshot_ms": max(p.book.snapshot_ms for p in self.report.profiles),
            "item_id": item.product_id, "item_name": item.name,
            "market_rows": len(self.report.profiles), "small_capital": "2m",
            "forge_item": forge.product_id, "forge_hours_on": forge.forge_hours,
            "forge_hours_off": next(p.forge_hours for p in self.without.profiles
                                    if p.product_id == forge.product_id)}))
        try:
            result = subprocess.run(
                [NODE, "--test", "--test-reporter=tap", *map(str, JS_TESTS)],
                capture_output=True, text=True, timeout=300,
                env={**os.environ, "SITE_DIR": str(self.out), "SITE_PASSWORD": PASSWORD})
        finally:
            (self.out / "expected.json").unlink()
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-2000:])
        self.assertIn("# skipped 0", result.stdout)


class SiteCommandTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db_path = Path(self.folder.name) / "skyblock.sqlite3"
        db, _ = fixture_db()
        db.execute("VACUUM INTO ?", (str(self.db_path),))
        db.close()
        self.settings = Path(self.folder.name) / "settings.toml"
        self.settings.write_text('watched_items = ["Enchanted Diamond", "Nonsense Item"]\n'
                                 "today_rows = 3\n")

    def tearDown(self):
        self.folder.cleanup()

    def site(self, password):
        out, err = io.StringIO(), io.StringIO()
        environ = {key: value for key, value in os.environ.items() if key != website.PASSWORD_ENV}
        if password:
            environ[website.PASSWORD_ENV] = password
        with mock.patch.dict(os.environ, environ, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--db", str(self.db_path), "site", str(Path(self.folder.name) / "site"),
                             "--settings", str(self.settings)])
        return code, out.getvalue(), err.getvalue()

    def test_it_refuses_without_a_password(self):
        code, _, err = self.site(None)
        self.assertEqual(code, 1)
        self.assertIn(website.PASSWORD_ENV, err)

    def test_it_builds_with_the_settings_file(self):
        code, out, _ = self.site(PASSWORD)
        self.assertEqual(code, 0, out)
        self.assertIn("data.bin", out)
        self.assertIn("Nonsense Item", out)   # an unknown watched item is a warning
        data = website.read_data(website.derive_key(PASSWORD),
                                 (Path(self.folder.name) / "site" / "data.bin").read_bytes())
        self.assertEqual(data["settings"]["today_rows"], 3)
        self.assertEqual([row[0] for row in data["watched"]["rows"]], ["Enchanted Diamond"])
        self.assertTrue(any("Nonsense Item" in warning for warning in data["warnings"]))
        self.assertEqual(data["without_quick_forge"]["mayor"]["quick_forge"], 0)

    def test_without_quick_forge_in_the_settings_there_is_no_switch(self):
        self.settings.write_text("quick_forge = 0\n")
        code, out, _ = self.site(PASSWORD)
        self.assertEqual(code, 0, out)
        data = website.read_data(website.derive_key(PASSWORD),
                                 (Path(self.folder.name) / "site" / "data.bin").read_bytes())
        self.assertIsNone(data["without_quick_forge"])
        self.assertEqual(data["mayor"]["quick_forge"], 0)


if __name__ == "__main__":
    unittest.main()
