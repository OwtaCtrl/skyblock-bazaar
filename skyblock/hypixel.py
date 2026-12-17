"""Hypixel's public SkyBlock endpoints: Bazaar, items and election.

Hypixel names the Bazaar sides from the taker's point of view. `buy_summary`
lists sell offers, the prices an instant buy pays. `sell_summary` lists buy
orders, the prices an instant sell receives. This module renames them once,
and everything downstream uses:

    ask = the lowest sell offer (what you pay to buy now)
    bid = the highest buy order (what you get to sell now)
"""

import math
import re
from dataclasses import dataclass, field

BAZAAR_URL = "https://api.hypixel.net/v2/skyblock/bazaar"
ITEMS_URL = "https://api.hypixel.net/v2/resources/skyblock/items"
ELECTION_URL = "https://api.hypixel.net/v2/resources/skyblock/election"

MAX_TIMESTAMP_MS = 253_402_300_799_000  # 9999-12-31
NEAR_TOP = 0.01    # "within 1% of the best price": the competition for the #1 spot
DEPTH_BAND = 0.05  # "within 5%": depth available for a larger exit
FORMATTING = re.compile("§.")  # Minecraft colour and style codes
# Icons from the game's resource pack, such as the Mining Fortune symbol. Other fonts show
# them as empty boxes, and the text reads fine without them.
GAME_ICONS = re.compile("[\ue000-\uf8ff]")

# quick_status field -> column. The buy* fields describe the ask side.
QUICK_STATUS = {
    "buyVolume": "ask_units_total",
    "buyOrders": "ask_orders_total",
    "sellVolume": "bid_units_total",
    "sellOrders": "bid_orders_total",
    "buyMovingWeek": "instant_buys_7d",
    "sellMovingWeek": "instant_sells_7d",
}


@dataclass
class BazaarSnapshot:
    snapshot_ms: int
    summaries: list = field(default_factory=list)  # one dict per product
    levels: list = field(default_factory=list)     # (product, side, level, price, units, orders)
    samples: list = field(default_factory=list)    # (product, sample_ms, ask, bid)
    skipped: list = field(default_factory=list)    # products with invalid data


def timestamp_ms(value):
    if type(value) is not int or not 0 < value <= MAX_TIMESTAMP_MS:
        raise ValueError(f"invalid timestamp {value!r}")
    return value


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError(f"invalid count {value!r}")
    return value


def _levels(entries, highest_first):
    levels = []
    for entry in entries:
        price, units, orders = entry["pricePerUnit"], entry["amount"], entry["orders"]
        if (type(price) not in (int, float) or not math.isfinite(price) or price <= 0
                or type(units) is not int or units <= 0
                or type(orders) is not int or orders <= 0):
            raise ValueError("invalid order book level")
        levels.append((float(price), units, orders))
    return sorted(levels, key=lambda level: level[0], reverse=highest_first)


def _side_summary(prefix, levels):
    """Summarise one side of the book. `levels` are sorted best first."""
    best = levels[0][0] if levels else None

    def within(fraction):
        if best is None:
            return []
        # Every level is on the worse side of the best price, so distance works for both sides.
        return [level for level in levels if abs(level[0] - best) <= best * fraction]

    top, near, band = within(0), within(NEAR_TOP), within(DEPTH_BAND)
    return {
        prefix: best,
        f"{prefix}_units_top": sum(units for _, units, _ in top),
        f"{prefix}_orders_top": sum(orders for _, _, orders in top),
        f"{prefix}_units_1pct": sum(units for _, units, _ in near),
        f"{prefix}_orders_1pct": sum(orders for _, _, orders in near),
        f"{prefix}_units_5pct": sum(units for _, units, _ in band),
        f"{prefix}_levels": len(levels),
    }


def parse_bazaar(payload):
    if payload.get("success") is not True or not isinstance(payload.get("products"), dict) \
            or not payload["products"]:
        raise ValueError("Hypixel response did not contain a successful Bazaar snapshot")
    snapshot = BazaarSnapshot(timestamp_ms(payload.get("lastUpdated")))
    for product_id, product in payload["products"].items():
        try:
            asks = _levels(product["buy_summary"], highest_first=False)
            bids = _levels(product["sell_summary"], highest_first=True)
            totals = {column: _count(product["quick_status"][key])
                      for key, column in QUICK_STATUS.items()}
        except (KeyError, TypeError, ValueError):
            # One malformed product shouldn't block the whole snapshot.
            snapshot.skipped.append(product_id)
            continue
        summary = {"product_id": product_id,
                   **_side_summary("ask", asks), **_side_summary("bid", bids), **totals}
        snapshot.summaries.append(summary)
        for side, levels in (("ask", asks), ("bid", bids)):
            snapshot.levels.extend((product_id, side, rank, *level)
                                   for rank, level in enumerate(levels, start=1))
        if asks or bids:
            snapshot.samples.append((product_id, snapshot.snapshot_ms, summary["ask"], summary["bid"]))
    return snapshot


def clean_text(text):
    return " ".join(GAME_ICONS.sub(" ", FORMATTING.sub("", text or "")).split())


def parse_items(payload):
    """Return (last_updated_ms, items). Items without an NPC price get None."""
    if payload.get("success") is not True or not isinstance(payload.get("items"), list):
        raise ValueError("Hypixel response did not contain the item list")
    items = []
    for item in payload["items"]:
        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id:
            continue
        price = item.get("npc_sell_price")
        valid_price = type(price) in (int, float) and math.isfinite(price) and price > 0
        items.append({
            "item_id": item_id,
            "name": clean_text(item.get("name")),
            "tier": item.get("tier"),
            "category": item.get("category"),
            "npc_sell_price": float(price) if valid_price else None,
            "unstackable": int(bool(item.get("unstackable"))),
        })
    return timestamp_ms(payload.get("lastUpdated")), items


def parse_election(payload):
    """The current mayor and minister with their perks, plus any election in progress."""
    if payload.get("success") is not True or not isinstance(payload.get("mayor"), dict):
        raise ValueError("Hypixel response did not contain the current mayor")
    mayor = payload["mayor"]
    perks = [{"holder": "mayor", "name": clean_text(perk["name"]),
              "description": clean_text(perk.get("description"))}
             for perk in mayor.get("perks", [])]
    minister = mayor.get("minister")
    if minister:
        perk = minister["perk"]
        perks.append({"holder": "minister", "name": clean_text(perk["name"]),
                      "description": clean_text(perk.get("description"))})
    current = payload.get("current")
    election = None
    if current:
        election = {
            "year": current.get("year"),
            "candidates": [{"name": candidate["name"], "votes": candidate.get("votes")}
                           for candidate in current.get("candidates", [])],
        }
    return {
        "year": (mayor.get("election") or {}).get("year"),
        "mayor": mayor["name"],
        "minister": minister["name"] if minister else None,
        "perks": perks,
        "current_election": election,
    }
