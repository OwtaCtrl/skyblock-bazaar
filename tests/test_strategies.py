import unittest
from types import SimpleNamespace

from openpyxl import Workbook

from skyblock import lists, market, neu, profile, store
from skyblock.book import outbid, undercut
from skyblock.market import Recipe
from skyblock.settings import Settings
from skyblock.strategies import Row, craft, flip, forge
from support import ENCHANTS, neu_zip
from test_profile import DAY_MS, NOW

TAX = Settings().tax_rate


class Market:
    """Profiles for made-up products, built the same way update builds them."""

    def __init__(self):
        self.db = store.connect(":memory:")
        self.profiles = {}

    def close(self):
        self.db.close()

    def add(self, product_id, ask, bid, buys=100.0, sells=100.0, history=None,
            rivals=(0, 0), settings=Settings(), asks=None):
        """`buys` and `sells`: instant trades per hour. `history`: daily midpoints before NOW.
        `asks`: sell-offer levels (price, units, orders); by default one deep level at `ask`."""
        if history:
            samples = [(NOW - offset * DAY_MS, mid * 1.001, mid * 0.999)
                       for offset, mid in enumerate(history, start=1)]
            store.save_samples(self.db, product_id, "hypixel", samples)
        summary = {"product_id": product_id, "ask": ask, "bid": bid,
                   "ask_units_top": 1000, "bid_units_top": 1000,
                   "ask_orders_1pct": rivals[0], "bid_orders_1pct": rivals[1],
                   "instant_buys_7d": buys * 168, "instant_sells_7d": sells * 168}
        asks = asks if asks is not None else [(ask, 10**9, 1)] if ask else []
        bids = [(bid, 10**9, 1)] if bid else []
        book = market.Book(NOW, summary, asks, bids)
        self.profiles[product_id] = profile.build(self.db, book, product_id, 1, settings)
        return self.profiles[product_id]


def gem_recipes(gem="TEST"):
    return [
        Recipe(1, f"PERFECT_{gem}_GEM", "forge", 1, 72_000, None,
               {f"FLAWLESS_{gem}_GEM": 5, f"{gem}_CRYSTAL": 1}),
        Recipe(2, f"FLAWLESS_{gem}_GEM", "crafting", 1, None, None, {f"FINE_{gem}_GEM": 80}),
        Recipe(3, f"FINE_{gem}_GEM", "crafting", 1, None, None, {f"FLAWED_{gem}_GEM": 80}),
        Recipe(4, f"FLAWED_{gem}_GEM", "crafting", 1, None, None, {f"ROUGH_{gem}_GEM": 80}),
    ]


class ForgeTest(unittest.TestCase):
    def setUp(self):
        self.market = Market()

    def tearDown(self):
        self.market.close()

    def gems(self, flawed_bid=100.0):
        m = self.market
        m.add("PERFECT_TEST_GEM", 10_000_000, 9_000_000, buys=2)
        m.add("FLAWLESS_TEST_GEM", 1_100_000, 1_000_000)
        m.add("FINE_TEST_GEM", 11_000, 10_000)
        m.add("FLAWED_TEST_GEM", 110, flawed_bid, sells=100_000)
        m.add("ROUGH_TEST_GEM", 2, 1, sells=1_000_000)

    def run_forge(self, recipes, settings=Settings(), mayor=0.25):
        return forge.run(recipes, self.market.profiles, settings, mayor, {})

    def test_rows_compare_the_output_with_its_7_day_level(self):
        self.gems()
        perfect = self.market.add("PERFECT_TEST_GEM", 10_000_000, 9_000_000, buys=2,
                                  history=[8_000_000] * 3 + [7_000_000] * 4)
        rows, _, _ = self.run_forge(gem_recipes())
        self.assertAlmostEqual(rows[0].deviation, 9_500_000 / perfect.baseline7.mid - 1)
        self.assertGreater(rows[0].deviation, 0.15)
        self.assertEqual(rows[0].details["7-day offer"], perfect.baseline7.ask)
        self.assertNotEqual(perfect.baseline7.ask, perfect.baseline3.ask)

    def test_perfect_gem_uses_the_cheapest_tier_that_fits_the_order_slots(self):
        self.gems()
        rows, unpriced, uses = self.run_forge(gem_recipes())
        self.assertEqual((len(rows), unpriced), (1, []))
        row = rows[0]
        flawed_per_job = 5 * 80 * 80
        cost = flawed_per_job * outbid(100.0)
        value = undercut(10_000_000) * (1 - TAX)
        self.assertAlmostEqual(row.capital, cost)          # the crystal is free
        self.assertAlmostEqual(row.profit, value - cost)
        slot_hours = 20 * 0.7 * 0.75 + 5 / 60
        self.assertAlmostEqual(row.rank, (value - cost) / slot_hours)

        chosen = [u for u in uses if u.chosen]
        self.assertEqual([u.route.tier for u in chosen], ["FLAWED_TEST_GEM"])
        rough = next(u for u in uses if u.route.tier == "ROUGH_TEST_GEM")
        self.assertEqual(rough.units_bought, 7 * 5 * 80 ** 3)            # 17.92 million
        self.assertEqual(rough.buy_orders, 250)
        self.assertFalse(rough.fits)
        self.assertLess(rough.cost_per_job, chosen[0].cost_per_job)    # cheaper, but doesn't fit
        flawed = chosen[0]
        self.assertEqual(flawed.buy_orders, 4)
        self.assertAlmostEqual(flawed.buy_hours, flawed.units_bought / 100_000)
        # Every tier from Flawed up passes through the inventory: 130 + 2 + 1 loads.
        self.assertEqual(flawed.trips, 130 + 2 + 1)
        self.assertIn("About 133 minutes", row.reason)

    def test_slots_making_more_than_the_market_buys_are_flagged(self):
        self.gems()
        row = self.run_forge(gem_recipes())[0][0]
        # 7 slots make 7 * 24 / 7.96 = 21 a day; buyers take 2 * 24 = 48 a day.
        self.assertFalse(any("a day" in note for note in row.warnings))
        self.market.add("PERFECT_TEST_GEM", 10_000_000, 9_000_000, buys=0.5)
        row = self.run_forge(gem_recipes())[0][0]
        self.assertTrue(any("instant buyers take about 12.0 a day" in note for note in row.warnings))

    def test_warns_when_no_route_fits(self):
        self.market.add("PERFECT_TEST_GEM", 10_000_000, 9_000_000)
        self.market.add("ROUGH_TEST_GEM", 2, 1)
        row = self.run_forge(gem_recipes())[0][0]
        self.assertTrue(any("needs 250 buy orders" in note for note in row.warnings), row.warnings)

    def test_coins_count_and_unpriced_recipes_are_listed(self):
        self.gems()
        recipes = gem_recipes() + [
            Recipe(5, "DRILL", "forge", 1, 3600, None, {"FLAWLESS_TEST_GEM": 1}),
            Recipe(6, "FINE_TEST_GEM", "forge", 2, 3600, None,
                   {"SKYBLOCK_COIN": 1000, "MYSTERY": 1}),
            Recipe(7, "ROUGH_TEST_GEM", "forge", 10, 3600, None,
                   {"SKYBLOCK_COIN": 5, "FLAWED_TEST_GEM": 0}),
        ]
        rows, unpriced, _ = self.run_forge(recipes, mayor=0)
        reasons = {row.action: row.reason for row in unpriced}
        self.assertIn("output isn't on the Bazaar", reasons["Forge DRILL"])
        self.assertIn("MYSTERY can't be bought", reasons["Forge FINE_TEST_GEM"])
        rough = next(row for row in rows if row.product_id == "ROUGH_TEST_GEM")
        self.assertAlmostEqual(rough.capital, 5)
        self.assertAlmostEqual(rough.profit, undercut(2) * (1 - TAX) * 10 - 5)

    def test_spiking_output_marks_the_row_doubtful(self):
        self.gems()
        self.market.add("PERFECT_TEST_GEM", 15_000_000, 14_000_000, buys=2,
                        history=[10_000_000 * (1 + 0.01 * (-1) ** day) for day in range(10)])
        row = self.run_forge(gem_recipes())[0][0]
        self.assertTrue(row.flagged)
        self.assertTrue(any(note.startswith("Price spike") for note in row.warnings))


class FlipTest(unittest.TestCase):
    def setUp(self):
        self.market = Market()

    def tearDown(self):
        self.market.close()

    def test_active_flips_rank_by_hourly_capacity(self):
        m = self.market
        m.add("FAST", 103.0, 100.0, buys=1000, sells=500, rivals=(3, 4))
        m.add("RICH", 2_000_000.0, 1_800_000.0, buys=2, sells=4)
        m.add("THIN_MARGIN", 100.5, 100.0, buys=10_000, sells=10_000)   # below 1% after tax
        m.add("SLOW", 200.0, 100.0, buys=0.5, sells=0.5)                # 4 h round trip
        rows = flip.active(m.profiles, Settings())
        self.assertEqual([row.product_id for row in rows], ["RICH", "FAST"])
        fast = rows[1]
        profit = undercut(103.0) * (1 - TAX) - outbid(100.0)
        self.assertAlmostEqual(fast.profit, profit)
        self.assertAlmostEqual(fast.rank, profit * 500)
        self.assertAlmostEqual(fast.capital, outbid(100.0) * 500)
        self.assertAlmostEqual(fast.hours, 1 / 500 + 1 / 1000)
        self.assertEqual(fast.flow, 500)
        self.assertEqual((fast.details["Offers within 1%"], fast.details["Orders within 1%"]), (3, 4))
        self.assertIsNone(fast.deviation)   # no history yet
        self.assertIn("No price history yet", fast.warnings[0])
        self.assertFalse(fast.flagged)
        longer = flip.active(m.profiles, Settings(active_max_hours=5))
        self.assertIn("SLOW", [row.product_id for row in longer])

    def test_wide_spread_in_a_busy_market_is_highlighted_not_doubted(self):
        m = self.market
        busy = m.add("BUSY", 390_000.0, 134_000.0, buys=700, sells=900)
        quiet = m.add("QUIET", 390_000.0, 134_000.0, buys=2, sells=2)
        self.assertTrue(busy.highlights[0].startswith("Wide spread: a flip returns +187.8%"))
        self.assertEqual((busy.flags, quiet.highlights, quiet.flags), ([], [], []))
        rows = {row.product_id: row for row in flip.active(m.profiles, Settings(active_max_hours=2))}
        self.assertEqual((rows["BUSY"].highlight, rows["BUSY"].flagged), (True, False))
        self.assertTrue(rows["BUSY"].warnings[0].startswith("Wide spread"))
        self.assertEqual((rows["QUIET"].highlight, rows["QUIET"].flagged), (False, False))

    def test_patient_flip_uses_the_lowest_recent_offer_level(self):
        m = self.market
        # Offers have been lower than today's on recent days: 50m, so the exit is about 50m.
        m.add("BOOK", 60_000_000.0, 40_000_000.0, buys=0.1, sells=0.1,
              history=[50_000_000.0] * 7)
        m.add("CHEAP", 2_000_000.0, 1_500_000.0, buys=0.1, sells=0.1)        # under 1m profit
        m.add("DEAD", 90_000_000.0, 10_000_000.0, buys=0, sells=0.1)         # nobody buys
        rows = flip.patient(m.profiles, Settings())
        self.assertEqual([row.product_id for row in rows], ["BOOK"])
        row = rows[0]
        exit_price = 50_000_000 * 1.001     # the 7-day median offer, below today's
        self.assertAlmostEqual(row.details["Conservative exit"], exit_price, places=0)
        net = exit_price * (1 - TAX)
        self.assertAlmostEqual(row.profit, net - outbid(40_000_000.0), places=0)
        self.assertAlmostEqual(row.details["Highest bid"], net - 1_000_000, places=0)
        self.assertEqual(row.details["Units under the sell-offer limit"], 19)
        self.assertAlmostEqual(row.hours, 20)

    def test_patient_flip_without_history_says_so(self):
        self.market.add("NEW", 60_000_000.0, 40_000_000.0, buys=0.1, sells=0.1)
        row = flip.patient(self.market.profiles, Settings())[0]
        self.assertEqual(row.details["Conservative exit"], undercut(60_000_000.0))
        self.assertIn("No price history, so the exit is today's offer alone.", row.warnings)


class CraftTest(unittest.TestCase):
    def setUp(self):
        self.market = Market()

    def tearDown(self):
        self.market.close()

    def test_crafting_recipes_rank_by_capacity(self):
        m = self.market
        m.add("BLOCK", 2000.0, 1900.0, buys=30)
        m.add("RAW", 11.0, 10.0, sells=10_000)
        m.add("POOR", 1000.0, 900.0)
        recipes = [Recipe(1, "BLOCK", "crafting", 2, None, None, {"RAW": 160}),
                   Recipe(2, "POOR", "crafting", 1, None, None, {"RAW": 160}),
                   Recipe(3, "BLOCK", "crafting", 1, None, None, {"UNKNOWN": 1})]
        rows, _ = craft.run(recipes, m.profiles, Settings(), {})
        self.assertEqual([row.action for row in rows], ["Craft 2 Block"])
        row = rows[0]
        profit = undercut(2000.0) * (1 - TAX) * 2 - 160 * outbid(10.0)
        self.assertAlmostEqual(row.profit, profit)
        self.assertAlmostEqual(row.flow, 15)                  # 30 bought per hour, 2 per craft
        self.assertAlmostEqual(row.rank, profit * 15)
        self.assertAlmostEqual(row.hours, 160 / 10_000 + 2 / 30)

    def test_craft_rows_compare_the_output_with_its_7_day_level(self):
        m = self.market
        block = m.add("BLOCK", 2000.0, 1900.0, buys=30, history=[2400.0] * 3 + [2600.0] * 4)
        m.add("RAW", 11.0, 10.0, sells=10_000)
        rows, _ = craft.run([Recipe(1, "BLOCK", "crafting", 2, None, None, {"RAW": 160})],
                            m.profiles, Settings(), {})
        self.assertAlmostEqual(rows[0].deviation, block.deviation)
        self.assertLess(rows[0].deviation, -0.2)
        self.assertEqual(rows[0].details["7-day offer"], block.baseline7.ask)
        self.assertNotEqual(block.baseline7.ask, block.baseline3.ask)

    def test_book_combining_from_the_cheapest_level(self):
        m = self.market
        m.add("ENCHANTMENT_ULTIMATE_TEST_1", 110_000.0, 100_000.0, sells=50)
        m.add("ENCHANTMENT_ULTIMATE_TEST_2", 300_000.0, 290_000.0, sells=50)
        m.add("ENCHANTMENT_ULTIMATE_TEST_5", 2_600_000.0, 2_400_000.0, buys=1)
        rows, left_out = craft.run([], m.profiles, Settings(), {})
        self.assertEqual(left_out, 0)
        actions = sorted(row.action for row in rows)
        # Level V comes from 16 level I (1.6m), not 8 level II (2.3m); level II pays as well.
        self.assertEqual(actions, ["Combine 16 level I into Ultimate Test V",
                                   "Combine 2 level I into Ultimate Test II"])
        row = next(row for row in rows if row.action.endswith(" V"))
        self.assertAlmostEqual(row.profit, undercut(2_600_000.0) * (1 - TAX)
                               - 16 * outbid(100_000.0))

    def test_rows_say_what_the_inputs_cost_bought_now(self):
        m = self.market
        m.add("BLOCK", 2000.0, 1900.0, buys=30)
        m.add("RAW", 11.0, 10.0, sells=10_000, asks=[(11.0, 100, 2), (12.0, 1000, 5)])
        m.add("ENCHANTMENT_ULTIMATE_TEST_1", 110_000.0, 100_000.0, sells=50,
              asks=[(110_000.0, 10, 3), (115_000.0, 4, 1)])
        m.add("ENCHANTMENT_ULTIMATE_TEST_5", 2_600_000.0, 2_400_000.0, buys=1)
        recipes = [Recipe(1, "BLOCK", "crafting", 2, None, None, {"RAW": 160})]
        rows, _ = craft.run(recipes, m.profiles, Settings(), {})
        block = next(row for row in rows if row.product_id == "BLOCK")
        self.assertEqual(block.details["Inputs bought now"], 100 * 11.0 + 60 * 12.0)
        self.assertAlmostEqual(block.details["Profit if bought now"],
                               undercut(2000.0) * (1 - TAX) * 2 - 1820.0)
        self.assertAlmostEqual(block.details["Input cost"], 160 * outbid(10.0))
        # Only 14 level I books are on offer, so 16 can't be bought now.
        book = next(row for row in rows if row.action.startswith("Combine 16"))
        self.assertIsNone(book.details["Inputs bought now"])
        self.assertIsNone(book.details["Profit if bought now"])
        self.assertEqual(list(block.details)[:6], ["Return", "Sell offer", "7-day offer", "Input cost",
                                                   "Inputs bought now", "Profit if bought now"])
        self.assertEqual(list(block.details)[-1], "Rival offers")

    def test_levels_that_probably_only_drop_are_left_out(self):
        m = self.market
        m.add("ENCHANTMENT_SHARPNESS_5", 1000.0, 900.0, sells=50)
        m.add("ENCHANTMENT_SHARPNESS_6", 9_000_000.0, 8_000_000.0)
        m.add("ENCHANTMENT_SHARPNESS_4", 300.0, 290.0, sells=50)
        costs = neu.parse_enchant_costs(neu_zip())
        self.assertEqual(costs["SHARPNESS"], [10, 15, 20, 25, 30, 100, 200])
        self.assertNotIn("BROKEN", costs)
        db_costs = {name: dict(enumerate(levels, start=1)) for name, levels in costs.items()}
        self.assertTrue(craft.probably_drops("SHARPNESS", 6, db_costs))
        self.assertFalse(craft.probably_drops("SHARPNESS", 5, db_costs))
        self.assertTrue(craft.probably_drops("LIFE_STEAL", 5, db_costs))
        self.assertFalse(craft.probably_drops("UNKNOWN", 5, db_costs))
        rows, _ = craft.run([], m.profiles, Settings(), db_costs)
        self.assertEqual([row.action for row in rows], ["Combine 2 level IV into Sharpness V"])

    def test_enchantments_that_level_up_through_use_are_left_out(self):
        m = self.market
        for level in range(1, 11):
            m.add(f"ENCHANTMENT_COMPACT_{level}", 1000.0 * 4 ** level, 900.0 * 4 ** level, sells=50)
        self.assertEqual(craft.run([], m.profiles, Settings(), {})[0], [])


class NamesTest(unittest.TestCase):
    def test_fallback_names(self):
        self.assertEqual(market.fallback_name("ENCHANTMENT_ULTIMATE_LEGION_5"), "Ultimate Legion V")
        self.assertEqual(market.fallback_name("ENCHANTMENT_STRONG_MANA_10"), "Strong Mana X")
        self.assertEqual(market.fallback_name("ESSENCE_FOREST"), "Forest Essence")
        self.assertEqual(market.fallback_name("INK_SACK:3"), "Ink Sack 3")

    def test_enchant_costs_are_stored(self):
        db = store.connect(":memory:")
        store.replace_enchant_costs(db, {k.upper(): v for k, v in
                                         ENCHANTS["enchants_xp_cost"].items() if k != "broken"})
        self.assertEqual(store.enchant_costs(db)["LIFE_STEAL"][5], 200)
        db.close()


class TodayListTest(unittest.TestCase):
    def test_today_skips_rows_with_doubtful_prices(self):
        def row(name, rank, flagged=False, highlight=False):
            return Row(name, name, rank, 1.0, 1.0, 1.0, 1.0, 1, 0.1, flagged=flagged,
                       highlight=highlight)
        plans = SimpleNamespace(active=[row("A", 9, True), row("B", 8, highlight=True),
                                        row("C", 7, True), row("D", 6), row("E", 5)],
                                patient=[], forge=[row("F", 1, True)], craft=[])
        report = SimpleNamespace(settings=Settings(today_rows=2), plans=plans)
        sheet = Workbook().active
        lists.write_today_lists(sheet, 1, report)
        text = [[cell for cell in r if cell is not None] for r in sheet.iter_rows(values_only=True)]
        actions = [r[0] for r in text if r and r[0] in "ABCDEF"]
        self.assertEqual(actions, ["B", "D"])     # a highlighted row stays on Today...
        filled = {r[0].value: r[0].fill.fgColor.rgb for r in sheet.iter_rows() if r[0].value in ("B", "D")}
        self.assertEqual(filled, {"B": "00E2EFDA", "D": "00000000"})   # ...shaded green
        self.assertEqual(sheet["A1"].value, lists.HIGHLIGHT_NOTE)
        notes = [r[1] for r in text if len(r) > 1 and isinstance(r[1], str) and "doubtful" in r[1]]
        self.assertEqual(notes, ["2 higher-ranked rows with doubtful prices are only on the Flip tab.",
                                 "1 higher-ranked rows with doubtful prices are only on the Make tab."])


if __name__ == "__main__":
    unittest.main()
