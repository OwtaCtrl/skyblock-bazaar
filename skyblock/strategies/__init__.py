"""Strategies turn per-item profiles into ranked rows with the same core columns.

Every row says what to do, what it earns, what it ties up, how long it takes at
best, how much the market trades, how today's price compares with its 7-day
level, and how far the price can fall before it loses money. How contested a
row is goes among its details. Each strategy ranks by its own measure:

- forge: coins per Forge-slot hour
- craft and active flip: hourly profit capacity, the profit a #1 holder could
  make per hour if they took every instant trade on the slower side
- patient flip: profit per unit at a conservative exit

There is no combined score across strategies (see PLAN.md section 4).
"""

from dataclasses import dataclass, field

from ..book import outbid, undercut


@dataclass
class Row:
    action: str                 # what to do, in a few words
    product_id: str             # the item the row is about (the output for forge and craft)
    rank: float | None          # the strategy's ranking measure
    profit: float | None        # net coins per action, after tax
    capital: float | None       # coins tied up per action
    hours: float | None         # best-case time per action
    flow: float | None          # units per hour on the side that limits the action
    deviation: float | None     # today's midpoint against its 7-day level (the output's, if made)
    risk: float | None          # fall in the sale price that erases the profit
    warnings: list = field(default_factory=list)
    flagged: bool = False       # the price itself is in doubt (spike, thin top, empty side...)
    highlight: bool = False     # unusual and possibly profitable, such as a wide spread
    reason: str = ""
    details: dict = field(default_factory=dict)


def warnings(profile):
    """Highlights and market warnings, plus a note when there is no history to check them against."""
    notes = profile.highlights + profile.flags
    if profile.baseline7.days == 0:
        notes.append("No price history yet, so a spike can't be ruled out.")
    return notes


def buy_order_price(profile):
    """Your buy order: 0.1 above the highest order. None when nobody is bidding."""
    return outbid(profile.bid) if profile and profile.bid else None


def sell_offer_price(profile):
    """Your sell offer: 0.1 below the lowest offer. None when nothing is offered."""
    return undercut(profile.ask) if profile and profile.ask else None


def ranked(rows, limit=None):
    """Best first; rows without a rank last."""
    ordered = sorted(rows, key=lambda row: (row.rank is None, -(row.rank or 0), row.action))
    return ordered[:limit] if limit is not None else ordered
