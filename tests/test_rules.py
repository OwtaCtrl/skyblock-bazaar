import unittest

from skyblock import hypixel, rules
from support import load

TAX = 0.01125


class FlipArithmeticTest(unittest.TestCase):
    def test_profit_and_break_even(self):
        self.assertAlmostEqual(rules.flip_profit(100, 110, TAX), 110 * (1 - TAX) - 100)
        drop = rules.break_even_drop(100, 110, TAX)
        self.assertAlmostEqual(rules.flip_profit(100, 110 * (1 - drop), TAX), 0)
        self.assertLess(rules.break_even_drop(100, 100, TAX), 0)  # already a loss


class ForgeTest(unittest.TestCase):
    def test_reductions_multiply(self):
        self.assertAlmostEqual(rules.forge_hours(72_000, 0.30, 0.25), 10.5)  # observed in game
        self.assertAlmostEqual(rules.forge_hours(72_000, 0.30, 0.0), 14.0)

    def test_mayor_reduction_from_perk_text(self):
        perks = [{"holder": "mayor", "name": "Prospection", "description": "Mining minions work 25% faster."},
                 {"holder": "mayor", "name": "Molten Forge",
                  "description": "Decrease the time it takes to forge items by 25%."}]
        self.assertEqual(rules.mayor_forge_reduction(perks), 0.25)
        self.assertEqual(rules.mayor_forge_reduction(perks[:1]), 0.0)
        self.assertEqual(rules.mayor_forge_reduction([]), 0.0)

    def test_fixture_perks_parse(self):
        election = hypixel.parse_election(load("hypixel_election.json"))
        names = {perk["name"] for perk in election["perks"]}
        expected = 0.25 if "Molten Forge" in names else 0.0
        self.assertEqual(rules.mayor_forge_reduction(election["perks"]), expected)


class LimitsTest(unittest.TestCase):
    def test_buy_orders_and_inventory_trips(self):
        self.assertEqual(rules.buy_orders_needed(17_920_000, 71_680), 250)  # Rough gems for 7 Perfects
        self.assertEqual(rules.buy_orders_needed(35, 71_680), 1)
        self.assertEqual(rules.inventory_trips(2_240, 64, 35), 1)
        self.assertEqual(rules.inventory_trips(2_241, 64, 35), 2)


class ExitFloorTest(unittest.TestCase):
    BIDS = [(100.0, 2, 1), (90.0, 2, 1)]

    def test_bazaar_after_tax(self):
        floor = rules.exit_floor(self.BIDS, 3, TAX, None)
        self.assertAlmostEqual(floor.best, 290 * (1 - TAX))
        self.assertEqual((floor.source, floor.bazaar_complete), ("Bazaar", True))

    def test_npc_price_when_higher(self):
        floor = rules.exit_floor(self.BIDS, 3, TAX, 99.0)
        self.assertEqual((floor.best, floor.source), (297.0, "NPC"))

    def test_partial_depth_and_no_bids(self):
        self.assertFalse(rules.exit_floor(self.BIDS, 10, TAX, None).bazaar_complete)
        empty = rules.exit_floor([], 3, TAX, None)
        self.assertEqual((empty.best, empty.source), (None, None))


if __name__ == "__main__":
    unittest.main()
