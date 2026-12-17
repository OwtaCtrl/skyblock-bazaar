"""Order-book arithmetic.

A side of the book is a list of (price, units, orders) levels, best price
first: lowest first for asks, highest first for bids. Hypixel shows at most
30 levels per side, so a large order can run past the visible book.
"""

from dataclasses import dataclass

TICK = 0.1  # the Bazaar's price step for outbidding or undercutting


@dataclass(frozen=True)
class Fill:
    """The result of taking `requested` units from one side of the book."""
    requested: int
    units: int
    coins: float
    worst_price: float | None

    @property
    def complete(self):
        return self.units >= self.requested

    @property
    def average(self):
        return self.coins / self.units if self.units else None


def fill(levels, quantity):
    """Walk the book: what buying from asks (or selling into bids) `quantity` units costs."""
    units, coins, worst = 0, 0.0, None
    for price, available, _ in levels:
        if units >= quantity:
            break
        take = min(available, quantity - units)
        units += take
        coins += take * price
        worst = price
    return Fill(quantity, units, coins, worst)


def price_after(levels, units_ahead):
    """The price of the first level left once `units_ahead` units have traded.

    Listings that the next few minutes of instant trades would use up don't
    set the price for anyone placing an order now. If the visible book runs
    out, the deepest visible price is returned.
    """
    seen = 0
    for price, available, _ in levels:
        seen += available
        if seen > units_ahead:
            return price
    return levels[-1][0] if levels else None


def outbid(bid):
    """The price for a buy order that takes the #1 spot."""
    return (round(bid * 10) + 1) / 10


def undercut(ask):
    """The price for a sell offer that takes the #1 spot."""
    return (round(ask * 10) - 1) / 10
