"""Refresh the saved API responses that the tests read.

Run from the project root with: .venv/bin/python tests/make_fixtures.py

The script fetches live data and keeps a small subset, so the fixtures stay
readable and the repository stays small. Rerunning it changes the data, and
tests that check specific values may need updating afterwards.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

FIXTURES = Path(__file__).with_name("fixtures")
HEADERS = {"User-Agent": "SkyblockBazaarLocal/1.0"}

BAZAAR_URL = "https://api.hypixel.net/v2/skyblock/bazaar"
ITEMS_URL = "https://api.hypixel.net/v2/resources/skyblock/items"
ELECTION_URL = "https://api.hypixel.net/v2/resources/skyblock/election"
NEU_URL = "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/master/items/{}.json"
SKYTRACK_URL = "https://skytrack.twango.dev/data/items/{}.json"

# Each product covers a case the tests or later phases need.
PRODUCTS = {
    "ENCHANTED_DIAMOND": "liquid market, Skytrack sample",
    "ENCHANTED_DIAMOND_BLOCK": "Forge input for Refined Diamond",
    "REFINED_DIAMOND": "Forge output that trades on the Bazaar",
    "FLAWLESS_RUBY_GEM": "Forge input for Perfect Ruby",
    "PERFECT_RUBY_GEM": "high-value Forge output",
    "ROUGH_JADE_GEM": "cheapest gem tier, very high volume",
    "DIVAN_POWDER_COATING": "high-value, low-volume patient flip",
    "ENDSTONE_IDOL": "patient flip with a high NPC sell price",
    "REVENANT_FRAGMENT": "thin ask side that inflated v1 rankings",
    "SHARD_BILLYGOAT": "very wide quoted spread",
    "ENCHANTMENT_ULTIMATE_WISDOM_1": "book combining input",
    "ENCHANTMENT_ULTIMATE_WISDOM_5": "book combining output",
    "BOOSTER_COOKIE": "very liquid reference item",
    "SLIMERALD": "no buy orders at capture time",
    "SOLAR_PANEL": "no sell offers at capture time",
    "ENCHANTMENT_CAYENNE_1": "empty order book at capture time",
    "INK_SACK:3": "Bazaar ID with a damage value (NEU writes INK_SACK-3)",
}

# Recipe files covering each recipe shape the plan relies on.
NEU_ITEMS = [
    "REFINED_DIAMOND",       # Forge recipe, Bazaar inputs and output
    "PERFECT_RUBY_GEM",      # Forge recipe with a crystal input
    "DIVAN_DRILL",           # Forge recipe whose output is not on the Bazaar
    "ENCHANTED_DIAMOND_BLOCK",  # crafting-table recipe
    "ENCHANTED_COCOA",       # older top-level grid with a damage-value input
    "DIAMOND",               # older top-level grid with an output count of 9
]

SKYTRACK_ITEM = "enchanted-diamond"
SKYTRACK_DAYS = 2


def fetch(url):
    with urlopen(Request(url, headers=HEADERS), timeout=60) as response:
        return json.load(response)


def save(name, data):
    path = FIXTURES / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(FIXTURES.parent.parent)}")


def main():
    bazaar = fetch(BAZAAR_URL)
    missing = sorted(set(PRODUCTS) - set(bazaar["products"]))
    if missing:
        raise SystemExit(f"Products missing from the live Bazaar: {missing}")
    bazaar["products"] = {product: bazaar["products"][product] for product in PRODUCTS}
    save("hypixel_bazaar.json", bazaar)

    items = fetch(ITEMS_URL)
    wanted = set(PRODUCTS) | {"RUBY_CRYSTAL", "DIVAN_DRILL"}
    items["items"] = [item for item in items["items"] if item.get("id") in wanted]
    save("hypixel_items.json", items)

    save("hypixel_election.json", fetch(ELECTION_URL))

    for item in NEU_ITEMS:
        save(f"neu/{item}.json", fetch(NEU_URL.format(item)))

    # Keep the last few completed UTC days of 5-minute quotes.
    skytrack = fetch(SKYTRACK_URL.format(SKYTRACK_ITEM))
    midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = midnight.timestamp() - SKYTRACK_DAYS * 86400
    skytrack["bazaar"]["raw"] = [row for row in skytrack["bazaar"]["raw"]
                                 if start <= row[0] < midnight.timestamp()]
    skytrack["bazaar"]["hourly"] = skytrack["bazaar"]["hourly"][-48:]
    save(f"skytrack/{SKYTRACK_ITEM}.json", skytrack)

    save("manifest.json", {
        "captured_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "bazaar_last_updated_ms": bazaar["lastUpdated"],
        "products": PRODUCTS,
        "neu_items": NEU_ITEMS,
        "skytrack": {"item": SKYTRACK_ITEM, "completed_utc_days": SKYTRACK_DAYS},
    })


if __name__ == "__main__":
    main()
