"""Game rules and simple risk arithmetic: tax, Forge time, order limits and handling."""

import math
import re
from dataclasses import dataclass

from .book import fill

FORGE_PERK = re.compile(r"decrease the time it takes to forge[^0-9]*(\d+(?:\.\d+)?)%", re.IGNORECASE)


def net_of_tax(coins, tax_rate):
    return coins * (1 - tax_rate)


def flip_profit(buy_price, sell_price, tax_rate):
    """Coins per unit from buying at `buy_price` and selling at `sell_price` after tax."""
    return net_of_tax(sell_price, tax_rate) - buy_price


def break_even_drop(buy_price, sell_price, tax_rate):
    """How far (as a fraction) the sale price can fall before the flip stops making money."""
    return 1 - buy_price / (1 - tax_rate) / sell_price


def mayor_forge_reduction(perks):
    """The Forge-time reduction from the current mayor's or minister's perks, as a fraction."""
    for perk in perks:
        match = FORGE_PERK.search(perk.get("description", ""))
        if match:
            return float(match.group(1)) / 100
    return 0.0


def forge_hours(base_seconds, quick_forge, mayor_reduction):
    """Forge time. Quick Forge and the mayor's perk multiply (checked in game:
    a Perfect gemstone, 20 h base, takes 10h 30m with 30% and 25%)."""
    return base_seconds / 3600 * (1 - quick_forge) * (1 - mayor_reduction)


def buy_orders_needed(units, max_units_per_order):
    return math.ceil(units / max_units_per_order)


def inventory_trips(units, stack_size, free_slots):
    """Trips to move `units` through an inventory with `free_slots` free slots."""
    return math.ceil(units / (stack_size * free_slots))


@dataclass(frozen=True)
class ExitFloor:
    """The least you could recover by selling `quantity` right away."""
    bazaar_net: float | None      # selling into visible buy orders, after tax
    bazaar_complete: bool         # whether visible buy orders absorb the whole quantity
    npc_total: float | None       # selling to an NPC, which isn't taxed

    @property
    def best(self):
        # Both figures are lower bounds even when the visible bids run out:
        # units they don't cover are still worth at least nothing.
        options = [value for value in (self.bazaar_net, self.npc_total) if value is not None]
        return max(options) if options else None

    @property
    def source(self):
        if self.best is None:
            return None
        return "NPC" if self.best == self.npc_total else "Bazaar"


def exit_floor(bids, quantity, tax_rate, npc_price):
    sale = fill(bids, quantity)
    bazaar = net_of_tax(sale.coins, tax_rate) if sale.units else None
    npc = npc_price * quantity if npc_price else None
    return ExitFloor(bazaar, sale.complete, npc)
