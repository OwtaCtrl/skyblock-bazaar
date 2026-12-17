import copy
import unittest

from skyblock.hypixel import parse_bazaar, parse_election, parse_items
from support import load


class ParseBazaarTest(unittest.TestCase):
    def setUp(self):
        self.payload = load("hypixel_bazaar.json")
        self.snapshot = parse_bazaar(self.payload)
        self.summaries = {row["product_id"]: row for row in self.snapshot.summaries}

    def test_every_product_is_summarised(self):
        self.assertEqual(self.snapshot.snapshot_ms, self.payload["lastUpdated"])
        self.assertEqual(set(self.summaries), set(self.payload["products"]))
        self.assertEqual(self.snapshot.skipped, [])

    def test_ask_is_the_lowest_sell_offer_and_bid_the_highest_buy_order(self):
        product = self.payload["products"]["ENCHANTED_DIAMOND"]
        summary = self.summaries["ENCHANTED_DIAMOND"]
        asks = product["buy_summary"]
        bids = product["sell_summary"]
        best_ask = min(level["pricePerUnit"] for level in asks)
        best_bid = max(level["pricePerUnit"] for level in bids)
        self.assertEqual((summary["ask"], summary["bid"]), (best_ask, best_bid))

        near_asks = [level for level in asks if level["pricePerUnit"] <= best_ask * 1.01]
        near_bids = [level for level in bids if level["pricePerUnit"] >= best_bid * 0.99]
        self.assertEqual(summary["ask_units_1pct"], sum(level["amount"] for level in near_asks))
        self.assertEqual(summary["ask_orders_1pct"], sum(level["orders"] for level in near_asks))
        self.assertEqual(summary["bid_orders_1pct"], sum(level["orders"] for level in near_bids))
        top_ask = [level for level in asks if level["pricePerUnit"] == best_ask]
        self.assertEqual(summary["ask_orders_top"], sum(level["orders"] for level in top_ask))
        self.assertEqual((summary["ask_levels"], summary["bid_levels"]), (len(asks), len(bids)))

    def test_quick_status_totals(self):
        status = self.payload["products"]["BOOSTER_COOKIE"]["quick_status"]
        summary = self.summaries["BOOSTER_COOKIE"]
        self.assertEqual(summary["ask_units_total"], status["buyVolume"])
        self.assertEqual(summary["ask_orders_total"], status["buyOrders"])
        self.assertEqual(summary["bid_units_total"], status["sellVolume"])
        self.assertEqual(summary["instant_buys_7d"], status["buyMovingWeek"])
        self.assertEqual(summary["instant_sells_7d"], status["sellMovingWeek"])

    def test_depth_levels_are_ranked_best_first(self):
        levels = [level for level in self.snapshot.levels if level[0] == "PERFECT_RUBY_GEM"]
        for side, ascending in (("ask", True), ("bid", False)):
            prices = [level[3] for level in levels if level[1] == side]
            ranks = [level[2] for level in levels if level[1] == side]
            self.assertEqual(prices, sorted(prices, reverse=not ascending))
            self.assertEqual(ranks, list(range(1, len(ranks) + 1)))

    def test_unsorted_input_gives_the_same_result(self):
        payload = copy.deepcopy(self.payload)
        for side in ("buy_summary", "sell_summary"):
            payload["products"]["ENCHANTED_DIAMOND"][side].reverse()
        summary = {row["product_id"]: row for row in parse_bazaar(payload).summaries}
        self.assertEqual(summary["ENCHANTED_DIAMOND"], self.summaries["ENCHANTED_DIAMOND"])

    def test_empty_sides(self):
        self.assertIsNone(self.summaries["SLIMERALD"]["bid"])
        self.assertEqual(self.summaries["SLIMERALD"]["bid_units_top"], 0)
        self.assertIsNone(self.summaries["SOLAR_PANEL"]["ask"])
        cayenne = self.summaries["ENCHANTMENT_CAYENNE_1"]
        self.assertEqual((cayenne["ask"], cayenne["bid"], cayenne["ask_levels"]), (None, None, 0))
        sampled = {sample[0] for sample in self.snapshot.samples}
        self.assertNotIn("ENCHANTMENT_CAYENNE_1", sampled)  # nothing to record
        self.assertIn("SOLAR_PANEL", sampled)

    def test_a_malformed_product_is_skipped_not_fatal(self):
        payload = copy.deepcopy(self.payload)
        payload["products"]["BOOSTER_COOKIE"]["buy_summary"][0]["pricePerUnit"] = "lots"
        del payload["products"]["SLIMERALD"]["quick_status"]["sellMovingWeek"]
        snapshot = parse_bazaar(payload)
        self.assertEqual(sorted(snapshot.skipped), ["BOOSTER_COOKIE", "SLIMERALD"])
        self.assertEqual(len(snapshot.summaries), len(payload["products"]) - 2)

    def test_an_unusable_payload_is_rejected(self):
        for change in ({"success": False}, {"products": {}}, {"lastUpdated": "soon"}):
            with self.subTest(change):
                with self.assertRaises(ValueError):
                    parse_bazaar({**self.payload, **change})


class ParseItemsTest(unittest.TestCase):
    def test_npc_prices_and_names(self):
        last_updated, items = parse_items(load("hypixel_items.json"))
        self.assertGreater(last_updated, 0)
        by_id = {item["item_id"]: item for item in items}
        self.assertEqual(by_id["ENDSTONE_IDOL"]["npc_sell_price"], 1_000_000)
        self.assertIsNone(by_id["DIVAN_POWDER_COATING"]["npc_sell_price"])
        self.assertTrue(all("§" not in item["name"] for item in items))

    def test_zero_or_missing_prices_become_none(self):
        payload = {"success": True, "lastUpdated": 1, "items": [
            {"id": "A", "name": "§6A", "npc_sell_price": 0},
            {"id": "B", "name": "B", "npc_sell_price": 2.5, "unstackable": True},
            {"name": "no id"},
        ]}
        _, items = parse_items(payload)
        self.assertEqual([(item["item_id"], item["name"], item["npc_sell_price"],
                           item["unstackable"]) for item in items],
                         [("A", "A", None, 0), ("B", "B", 2.5, 1)])


class ParseElectionTest(unittest.TestCase):
    def test_fixture_mayor_and_minister(self):
        election = parse_election(load("hypixel_election.json"))
        self.assertTrue(election["mayor"])
        holders = [perk["holder"] for perk in election["perks"]]
        self.assertIn("mayor", holders)
        self.assertEqual(holders.count("minister"), 1 if election["minister"] else 0)
        for perk in election["perks"]:
            self.assertNotIn("§", perk["description"])

    def test_election_in_progress_and_no_minister(self):
        payload = {"success": True,
                   "mayor": {"name": "Diana", "perks": [{"name": "P", "description": "§aD +5\ue053 Fortune"}],
                             "election": {"year": 400}},
                   "current": {"year": 401, "candidates": [{"name": "Cole", "votes": 7}]}}
        election = parse_election(payload)
        self.assertEqual(election["minister"], None)
        self.assertEqual(election["perks"], [{"holder": "mayor", "name": "P", "description": "D +5 Fortune"}])
        self.assertEqual(election["current_election"],
                         {"year": 401, "candidates": [{"name": "Cole", "votes": 7}]})
        self.assertEqual(election["year"], 400)


if __name__ == "__main__":
    unittest.main()
