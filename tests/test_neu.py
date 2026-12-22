import json
import os
import unittest
from unittest import mock

from skyblock import neu
from support import FAKE_SHA, neu_zip


def recipes_for(recipes, output_id, kind):
    return [recipe for recipe in recipes if recipe["output_id"] == output_id and recipe["kind"] == kind]


class ParseRepoZipTest(unittest.TestCase):
    def setUp(self):
        broken = {"BROKEN.json": "{not json", "EMPTY_GRID.json": json.dumps(
            {"internalname": "EMPTY_GRID", "recipe": {cell: "" for cell in neu.GRID}})}
        self.recipes, self.unreadable = neu.parse_repo_zip(neu_zip(broken))

    def test_forge_recipes_keep_inputs_and_base_duration(self):
        [ruby] = recipes_for(self.recipes, "PERFECT_RUBY_GEM", "forge")
        self.assertEqual(ruby["inputs"], {"FLAWLESS_RUBY_GEM": 5, "RUBY_CRYSTAL": 1})
        self.assertEqual((ruby["duration_s"], ruby["output_count"]), (72_000, 1))
        [diamond] = recipes_for(self.recipes, "REFINED_DIAMOND", "forge")
        self.assertEqual(diamond["requirement"], "Requires: HotM 2")

    def test_coin_costs_are_inputs(self):
        [drill] = recipes_for(self.recipes, "DIVAN_DRILL", "forge")
        self.assertEqual(drill["inputs"]["SKYBLOCK_COIN"], 50_000_000)

    def test_grid_cells_are_summed(self):
        [block] = recipes_for(self.recipes, "ENCHANTED_DIAMOND_BLOCK", "crafting")
        self.assertEqual(block["inputs"], {"ENCHANTED_DIAMOND": 160})

    def test_older_grid_format_with_damage_values_and_output_counts(self):
        [cocoa] = recipes_for(self.recipes, "ENCHANTED_COCOA", "crafting")
        self.assertEqual(cocoa["inputs"], {"INK_SACK:3": 160})
        [diamond] = recipes_for(self.recipes, "DIAMOND", "crafting")
        self.assertEqual((diamond["inputs"], diamond["output_count"]), ({"DIAMOND_BLOCK": 1}, 9))

    def test_unreadable_files_are_counted_and_other_files_ignored(self):
        self.assertEqual(self.unreadable, 1)
        self.assertEqual(recipes_for(self.recipes, "EMPTY_GRID", "crafting"), [])


class ItemRecipesTest(unittest.TestCase):
    def test_same_recipe_in_both_formats_counts_once(self):
        grid = {cell: "" for cell in neu.GRID} | {"A1": "STONE:2"}
        item = {"internalname": "THING", "recipe": grid,
                "recipes": [{"type": "crafting", **grid}, {"type": "npc_shop", "cost": []}]}
        self.assertEqual(len(neu.item_recipes(item)), 1)


class IdsAndEntriesTest(unittest.TestCase):
    def test_damage_values_use_hypixel_colons(self):
        self.assertEqual(neu.to_hypixel_id("INK_SACK-3"), "INK_SACK:3")
        self.assertEqual(neu.to_hypixel_id("LOG_2-1"), "LOG_2:1")
        self.assertEqual(neu.to_hypixel_id("ZAP_RUNE;1"), "ZAP_RUNE;1")
        self.assertEqual(neu.to_hypixel_id("ENCHANTED_DIAMOND"), "ENCHANTED_DIAMOND")

    def test_entries(self):
        self.assertEqual(neu.parse_entry("INK_SACK-3:32"), ("INK_SACK:3", 32))
        self.assertEqual(neu.parse_entry("STONE"), ("STONE", 1))
        self.assertEqual(neu.parse_entry("POTION:0.5"), ("POTION", 0.5))
        for bad in ("STONE:0", "STONE:-1", "STONE:many"):
            with self.subTest(bad), self.assertRaises(ValueError):
                neu.parse_entry(bad)


class LatestCommitTest(unittest.TestCase):
    def test_accepts_only_a_commit_id(self):
        self.assertEqual(neu.latest_commit(lambda url, headers: f"{FAKE_SHA}\n".encode()),
                         FAKE_SHA)
        with self.assertRaises(ValueError):
            neu.latest_commit(lambda url, headers: b'{"message": "API rate limit exceeded"}')

    def test_the_job_token_is_sent_when_there_is_one(self):
        self.assertEqual(neu.commit_headers({}), neu.COMMIT_HEADERS)
        headers = neu.commit_headers({"GITHUB_TOKEN": "abc"})
        self.assertEqual(headers["Authorization"], "Bearer abc")
        self.assertEqual(headers["Accept"], neu.COMMIT_HEADERS["Accept"])
        sent = []
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "abc"}):
            neu.latest_commit(lambda url, headers: sent.append(headers) or f"{FAKE_SHA}\n".encode())
        self.assertEqual(sent[0]["Authorization"], "Bearer abc")


if __name__ == "__main__":
    unittest.main()
