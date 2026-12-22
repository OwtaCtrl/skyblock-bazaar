"""Refresh the saved API responses that the tests read.

Run from the project root with: .venv/bin/python tests/make_fixtures.py

The script fetches live data and keeps a small subset, so the fixtures stay
readable and the repository stays small. Rerunning it changes the data, and
tests that check specific values may need updating afterwards.

The Skytrack sample is made up, in Skytrack's format: the repository is public
and must not republish Skytrack's data. Regenerate only that file with
  .venv/bin/python tests/make_fixtures.py --skytrack-only
"""

import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

FIXTURES = Path(__file__).with_name("fixtures")
HEADERS = {"User-Agent": "SkyblockBazaarLocal/1.0"}

BAZAAR_URL = "https://api.hypixel.net/v2/skyblock/bazaar"
ITEMS_URL = "https://api.hypixel.net/v2/resources/skyblock/items"
ELECTION_URL = "https://api.hypixel.net/v2/resources/skyblock/election"
NEU_URL = "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/master/items/{}.json"

# Each product covers a case the tests or later phases need.
PRODUCTS = {
    "ENCHANTED_DIAMOND": "liquid market, made-up Skytrack-format sample",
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
SKYTRACK_SEED = 20261222


def skytrack_sample(capture_s, days=SKYTRACK_DAYS, seed=SKYTRACK_SEED):
    """Made-up 5-minute quotes in Skytrack's format for the completed UTC days before capture.

    Rows are [unix seconds, ask, bid], about 300 s apart with jitter and a few missing,
    like the real feed. Prices wander around 1,400 coins with a spread of about 3%.
    """
    rng = random.Random(seed)
    midnight = int(capture_s) // 86400 * 86400
    raw, ask, bid = [], 1400.0, 1358.0
    for slot in range(days * 288):
        if rng.random() < 0.35:  # the ask moves, drifting back toward a 3% spread
            ask *= 1 + rng.choice((-1, 1)) * rng.uniform(0.001, 0.01)
            ask = max(bid * 1.005, ask + 0.3 * (bid * 1.03 - ask))
        if rng.random() < 0.35:
            bid = min(ask * 0.995, bid * (1 + rng.choice((-1, 1)) * rng.uniform(0.001, 0.01)))
        if rng.random() < 0.01:
            continue  # the real feed skips a sample now and then
        when = midnight - days * 86400 + slot * 300 + 6 + rng.randint(-20, 20)
        raw.append([when, round(ask, 1), round(bid, 1)])
    hourly = []
    for start in range(midnight - days * 86400, midnight, 3600):
        rows = [row for row in raw if start <= row[0] < start + 3600]
        if rows:
            hourly.append([start, round(sum(r[1] for r in rows) / len(rows), 1),
                           round(sum(r[2] for r in rows) / len(rows), 1)])
    asks = [row[1] for row in raw]
    low, high = asks.index(min(asks)), asks.index(max(asks))
    last_day = [row for row in raw if row[0] >= raw[-1][0] - 86400]
    change = last_day[-1][1] - last_day[0][1]
    return {"bazaar": {
        "summary": {
            "sampleCount": len(raw), "firstTracked": raw[0][0], "lastTracked": raw[-1][0],
            "low": {"t": raw[low][0], "value": raw[low][1]},
            "high": {"t": raw[high][0], "value": raw[high][1]},
            "day": {"seconds": 86400, "startAt": last_day[0][0], "endAt": last_day[-1][0],
                    "start": last_day[0][1], "end": last_day[-1][1], "change": round(change, 1),
                    "changePct": change / last_day[0][1]},
        },
        "raw": raw,
        "hourly": hourly,
        "daily": [],
    }}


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

    save(f"skytrack/{SKYTRACK_ITEM}.json", skytrack_sample(bazaar["lastUpdated"] / 1000))

    save("manifest.json", {
        "captured_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "bazaar_last_updated_ms": bazaar["lastUpdated"],
        "products": PRODUCTS,
        "neu_items": NEU_ITEMS,
        "skytrack": {"item": SKYTRACK_ITEM, "completed_utc_days": SKYTRACK_DAYS, "made_up": True},
    })


def skytrack_only():
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    save(f"skytrack/{SKYTRACK_ITEM}.json", skytrack_sample(manifest["bazaar_last_updated_ms"] / 1000))
    manifest["products"]["ENCHANTED_DIAMOND"] = PRODUCTS["ENCHANTED_DIAMOND"]
    manifest["skytrack"]["made_up"] = True
    save("manifest.json", manifest)


if __name__ == "__main__":
    skytrack_only() if "--skytrack-only" in sys.argv else main()
