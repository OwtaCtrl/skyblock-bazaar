"""Craft: crafting recipes and book combining, priced entirely on the Bazaar.

Inputs are bought with buy orders at #1 and the output sold with a sell offer
at #1, after tax. Rows are ranked by hourly profit capacity: profit per craft
times the crafts per hour instant buyers of the output take. For comparison,
each row also says what the inputs cost bought at once from the sell offers.

Book combining: two books of one level make one of the next level, so 2^n books
of level L make one of level L+n. Only targets up to level V are listed.
Enchantments with ten levels on the Bazaar, such as Champion or Compact, level
up through use instead, so they are left out. So are levels whose anvil
experience cost (from NEU) at least doubles from the level below, the pattern
of levels that only drop, such as Sharpness VI. The anvil's experience cost
itself isn't counted.
"""

import re

from ..book import fill
from ..fmt import coins
from . import Row, buy_order_price, ranked, sell_offer_price, warnings

BOOK = re.compile(r"ENCHANTMENT_(.+)_(\d+)$")
MAX_COMBINED_LEVEL = 5
LEVELLED_BY_USE = 10   # enchantments with this many levels on the Bazaar don't combine
COST_JUMP = 2.0        # a level whose anvil cost at least doubles probably only drops


def probably_drops(enchantment, level, xp_costs):
    """True when NEU's anvil cost for `level` jumps from the level below."""
    costs = xp_costs.get(enchantment, {})
    below, this = costs.get(level - 1), costs.get(level)
    return bool(below and this and this >= COST_JUMP * below)
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}


def _row(action, product_id, output, output_count, inputs, profiles, settings, reason, extra):
    """A craft row, or None if it can't be priced or doesn't pay."""
    sell = sell_offer_price(output)
    if not sell:
        return None
    cost, slowest = 0.0, 0.0
    for item, count in inputs.items():
        price = buy_order_price(profiles.get(item))
        sells = profiles[item].instant_sells_per_hour if item in profiles else 0
        if not price or not sells:
            return None
        cost += price * count
        slowest = max(slowest, count / sells)
    value = sell * (1 - settings.tax_rate) * output_count
    profit = value - cost
    if profit <= 0 or profit / cost < settings.min_return:
        return None
    # Buying the inputs at once instead, from the lowest sell offers up. None when the
    # visible offers hold too few.
    fills = [fill(profiles[item].book.asks, count) for item, count in inputs.items()]
    now = sum(f.coins for f in fills) if all(f.complete for f in fills) else None
    crafts_per_hour = output.instant_buys_per_hour / output_count
    if crafts_per_hour <= 0:
        return None
    return Row(
        action=action,
        product_id=product_id,
        rank=profit * crafts_per_hour,
        profit=profit,
        capital=cost,
        hours=slowest + output_count / output.instant_buys_per_hour,
        flow=crafts_per_hour,
        deviation=output.deviation,
        risk=profit / value,
        warnings=warnings(output),
        flagged=bool(output.flags),
        highlight=bool(output.highlights),
        reason=reason + f" Sells for {coins(value)} after tax.",
        details={"Return": profit / cost, "Sell offer": sell, "7-day offer": output.baseline7.ask,
                 "Input cost": cost, "Inputs bought now": now,
                 "Profit if bought now": None if now is None else value - now, **extra,
                 "Rival offers": output.book.summary["ask_orders_1pct"]})


def recipes(all_recipes, profiles, settings):
    rows, seen = [], set()
    for recipe in all_recipes:
        output = profiles.get(recipe.output_id)
        if recipe.kind != "crafting" or not output or not recipe.inputs:
            continue
        if not all(item in profiles for item in recipe.inputs):
            continue
        listed = ", ".join(f"{count:,.0f} {profiles[item].name}"
                           for item, count in sorted(recipe.inputs.items()))
        name = output.name
        made = f"{recipe.output_count} " if recipe.output_count != 1 else ""
        row = _row(f"Craft {made}{name}", recipe.output_id, output, recipe.output_count,
                   recipe.inputs, profiles, settings, f"Craft from {listed}.",
                   {"Inputs": listed, "Output count": recipe.output_count})
        if row and (row.product_id, row.details["Inputs"]) not in seen:
            seen.add((row.product_id, row.details["Inputs"]))
            rows.append(row)
    return rows


def books(profiles, settings, xp_costs):
    """(rows, how many targets were left out because they probably only drop).

    One row per enchantment and target level, from the cheapest starting level.
    """
    levels = {}
    for product_id in profiles:
        match = BOOK.match(product_id)
        if match:
            levels.setdefault(match.group(1), {})[int(match.group(2))] = product_id
    rows, dropped = [], 0
    for enchantment, by_level in levels.items():
        if max(by_level) >= LEVELLED_BY_USE:
            continue
        for target in range(2, MAX_COMBINED_LEVEL + 1):
            if target not in by_level:
                continue
            if probably_drops(enchantment, target, xp_costs):
                dropped += 1
                continue
            options = []
            for start in range(1, target):
                if start not in by_level:
                    continue
                count = 2 ** (target - start)
                name = profiles[by_level[target]].name
                row = _row(f"Combine {count} level {ROMAN[start]} into {name}", by_level[target],
                           profiles[by_level[target]], 1, {by_level[start]: count}, profiles,
                           settings, f"Combine {count} level {ROMAN[start]} books in an anvil.",
                           {"Inputs": f"{count} {profiles[by_level[start]].name}",
                            "Output count": 1})
                if row:
                    options.append(row)
            if options:
                rows.append(max(options, key=lambda row: row.rank))
    return rows, dropped


def run(all_recipes, profiles, settings, xp_costs, limit=None):
    """(ranked rows, book targets left out because they probably only drop)."""
    book_rows, dropped = books(profiles, settings, xp_costs)
    return ranked(recipes(all_recipes, profiles, settings) + book_rows, limit), dropped
