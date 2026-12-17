"""The external data formats the plan relies on.

These tests pin down assumptions about Hypixel, NEU and Skytrack responses.
If a source changes its format, rerun tests/make_fixtures.py and these tests
show which assumption broke.
"""

import json
import re
import unittest
from pathlib import Path

FIXTURES = Path(__file__).with_name("fixtures")
INPUT = re.compile(r"^[A-Z0-9_;:.\-]+:\d+(\.\d+)?$")


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class HypixelBazaarFormatTest(unittest.TestCase):
    def setUp(self):
        self.products = load("hypixel_bazaar.json")["products"]

    def test_levels_carry_price_units_and_order_count(self):
        for product_id, product in self.products.items():
            for side in ("buy_summary", "sell_summary"):
                self.assertLessEqual(len(product[side]), 30, product_id)
                for level in product[side]:
                    self.assertEqual(set(level), {"amount", "pricePerUnit", "orders"})

    def test_sides_are_sorted_best_first(self):
        for product_id, product in self.products.items():
            asks = [level["pricePerUnit"] for level in product["buy_summary"]]
            bids = [level["pricePerUnit"] for level in product["sell_summary"]]
            self.assertEqual(asks, sorted(asks), product_id)
            self.assertEqual(bids, sorted(bids, reverse=True), product_id)
            if asks and bids:
                self.assertGreaterEqual(asks[0], bids[0], product_id)

    def test_quick_status_fields(self):
        expected = {"productId", "sellPrice", "sellVolume", "sellMovingWeek", "sellOrders",
                    "buyPrice", "buyVolume", "buyMovingWeek", "buyOrders"}
        for product in self.products.values():
            self.assertEqual(set(product["quick_status"]), expected)


class HypixelResourcesFormatTest(unittest.TestCase):
    def test_items_have_ids_and_optional_npc_prices(self):
        items = {item["id"]: item for item in load("hypixel_items.json")["items"]}
        self.assertIn("ENDSTONE_IDOL", items)
        self.assertGreater(items["ENDSTONE_IDOL"]["npc_sell_price"], 0)
        self.assertNotIn("npc_sell_price", items["DIVAN_POWDER_COATING"])

    def test_election_names_the_mayor_and_perks(self):
        mayor = load("hypixel_election.json")["mayor"]
        self.assertTrue(mayor["name"])
        for perk in mayor["perks"]:
            self.assertTrue(perk["name"])
            self.assertTrue(perk["description"])
        if mayor.get("minister"):
            self.assertTrue(mayor["minister"]["perk"]["name"])


class NeuRecipeFormatTest(unittest.TestCase):
    def forge_recipe(self, item):
        recipes = [recipe for recipe in load(f"neu/{item}.json")["recipes"]
                   if recipe["type"] == "forge"]
        self.assertEqual(len(recipes), 1)
        return recipes[0]

    def test_forge_recipes_list_inputs_and_seconds(self):
        recipe = self.forge_recipe("PERFECT_RUBY_GEM")
        self.assertEqual(recipe["duration"], 20 * 3600)
        self.assertEqual(sorted(recipe["inputs"]), ["FLAWLESS_RUBY_GEM:5", "RUBY_CRYSTAL:1"])
        self.assertEqual(self.forge_recipe("REFINED_DIAMOND")["inputs"],
                         ["ENCHANTED_DIAMOND_BLOCK:2"])

    def test_forge_inputs_can_include_coins(self):
        recipe = self.forge_recipe("DIVAN_DRILL")
        self.assertTrue(any(entry.startswith("SKYBLOCK_COIN:") for entry in recipe["inputs"]))
        for entry in recipe["inputs"]:
            self.assertRegex(entry, INPUT)

    def test_crafting_recipes_use_a_three_by_three_grid(self):
        recipe = next(recipe for recipe in load("neu/ENCHANTED_DIAMOND_BLOCK.json")["recipes"]
                      if recipe["type"] == "crafting")
        cells = [f"{row}{column}" for row in "ABC" for column in "123"]
        self.assertTrue(set(cells) <= set(recipe))
        filled = [recipe[cell] for cell in cells if recipe[cell]]
        self.assertEqual(filled, ["ENCHANTED_DIAMOND:32"] * 5)


class SkytrackFormatTest(unittest.TestCase):
    def test_raw_rows_are_time_ask_bid_every_five_minutes(self):
        raw = load("skytrack/enchanted-diamond.json")["bazaar"]["raw"]
        self.assertTrue(all(len(row) == 3 for row in raw))
        gaps = sorted(later[0] - earlier[0] for earlier, later in zip(raw, raw[1:]))
        self.assertEqual(gaps[len(gaps) // 2], 300)


if __name__ == "__main__":
    unittest.main()
