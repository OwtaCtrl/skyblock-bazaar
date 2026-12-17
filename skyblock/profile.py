"""Everything the calculations say about one item at one quantity.

Strategies (phase 4) and the workbook's Item tab (phase 3) build on this.
Prices for orders are conservative: your buy order outbids the top bid and
your sell offer undercuts the top ask, whatever is listed there.
"""

from dataclasses import dataclass, field

from . import history, market
from .fmt import age, coins, pct
from .book import TICK, Fill, fill, outbid, price_after, undercut
from .history import Baseline, Moves
from .rules import (ExitFloor, break_even_drop, buy_orders_needed, exit_floor, flip_profit,
                    forge_hours, inventory_trips, mayor_forge_reduction)
from .settings import Settings

DAY_MS = 24 * 3600 * 1000
HOUR_MS = 3600 * 1000
CONTEST_DAYS = 7
MAX_RISK_HORIZON_MS = 7 * DAY_MS  # orders expire after 7 days anyway
BUSY_PER_HOUR = 10                # instant trades per hour on each side for the wide-spread flag


@dataclass(frozen=True)
class Flip:
    buy_price: float          # your buy order, 0.1 above the top bid
    sell_price: float         # your sell offer, 0.1 below the top ask
    profit: float             # per unit, after tax
    break_even_drop: float    # fall in the sale price that erases the profit
    drop_moves: Moves | None  # how often the ask fell that far within the best-case sell time

    @property
    def return_rate(self):
        return self.profit / self.buy_price


@dataclass
class Profile:
    product_id: str
    name: str
    quantity: int
    book: market.Book
    live: bool
    ask: float | None
    bid: float | None
    realistic_ask: float | None
    realistic_bid: float | None
    buy_now: Fill
    sell_now: Fill
    instant_buys_per_hour: float
    instant_sells_per_hour: float
    buy_order_hours: float | None   # best case: holding #1 and taking every instant sell
    sell_offer_hours: float | None  # best case: holding #1 and taking every instant buy
    ask_changes_per_hour: float | None
    bid_changes_per_hour: float | None
    baseline3: Baseline
    baseline7: Baseline
    deviation: float | None         # midpoint against the 7-day midpoint, as a fraction
    volatility: float | None        # daily, as a fraction
    sigmas: float | None
    dense_days: float               # days of 5-minute history available
    flip: Flip | None
    exit: ExitFloor
    npc_price: float | None
    buy_orders: int
    inventory_trips: int
    forge_base_hours: float | None = None   # None when the Forge doesn't make this item
    forge_hours: float | None = None        # with Quick Forge and the mayor's perk
    mayor_forge_reduction: float = 0.0
    days: dict = field(default_factory=dict)        # {UTC date: history.Day}
    highlights: list = field(default_factory=list)  # unusual but possibly profitable, such as a wide spread
    flags: list = field(default_factory=list)       # reasons to doubt the price itself
    data_notes: list = field(default_factory=list)  # warnings about missing or old data

    @property
    def warnings(self):
        return self.highlights + self.flags + self.data_notes

    @property
    def mid(self):
        return (self.ask + self.bid) / 2 if self.ask and self.bid else None


def build(db, book, product_id, quantity, settings=Settings(), live=False, now_ms=None):
    summary = book.summary
    ask, bid = summary["ask"], summary["bid"]
    buys_per_hour = summary["instant_buys_7d"] / 168
    sells_per_hour = summary["instant_sells_7d"] / 168
    horizon = settings.thin_top_minutes / 60
    info = market.item(db, product_id)
    npc_price = info["npc_sell_price"] if info else None

    # History: daily figures from every source, intraday figures from 5-minute quotes.
    since = book.snapshot_ms - (settings.volatility_days + 2) * DAY_MS
    days = history.daily(market.samples(db, product_id, since))
    today = history.utc_day(book.snapshot_ms)
    baseline3 = history.baseline(days, today, 3)
    baseline7 = history.baseline(days, today, 7)
    volatility = history.daily_volatility(days, today, settings.volatility_days)
    dense = market.samples(db, product_id, since, source="skytrack")
    recent = [sample for sample in dense
              if sample[0] >= book.snapshot_ms - CONTEST_DAYS * DAY_MS]
    dense_days = (dense[-1][0] - dense[0][0]) / DAY_MS if len(dense) > 1 else 0.0

    mid = (ask + bid) / 2 if ask and bid else None
    deviation = mid / baseline7.mid - 1 if mid and baseline7.mid else None
    sigmas = deviation / volatility if deviation is not None and volatility else None

    buy_order_hours = quantity / sells_per_hour if sells_per_hour else None
    sell_offer_hours = quantity / buys_per_hour if buys_per_hour else None

    flip = None
    if ask and bid:
        buy_price, sell_price = outbid(bid), undercut(ask)
        profit = flip_profit(buy_price, sell_price, settings.tax_rate)
        drop = break_even_drop(buy_price, sell_price, settings.tax_rate)
        moves = None
        if dense and sell_offer_hours and profit > 0:
            horizon_ms = min(sell_offer_hours * HOUR_MS, MAX_RISK_HORIZON_MS)
            moves = history.move_frequency(dense, horizon_ms, drop, side="ask")
        flip = Flip(buy_price, sell_price, profit, drop, moves)

    stack = 1 if info and info["unstackable"] else settings.stack_size
    profile = Profile(
        product_id=product_id,
        name=info["name"] if info else market.fallback_name(product_id),
        quantity=quantity,
        book=book,
        live=live,
        ask=ask,
        bid=bid,
        realistic_ask=price_after(book.asks, buys_per_hour * horizon),
        realistic_bid=price_after(book.bids, sells_per_hour * horizon),
        buy_now=fill(book.asks, quantity),
        sell_now=fill(book.bids, quantity),
        instant_buys_per_hour=buys_per_hour,
        instant_sells_per_hour=sells_per_hour,
        buy_order_hours=buy_order_hours,
        sell_offer_hours=sell_offer_hours,
        ask_changes_per_hour=history.change_rate(recent, "ask"),
        bid_changes_per_hour=history.change_rate(recent, "bid"),
        baseline3=baseline3,
        baseline7=baseline7,
        deviation=deviation,
        volatility=volatility,
        sigmas=sigmas,
        dense_days=dense_days,
        flip=flip,
        exit=exit_floor(book.bids, quantity, settings.tax_rate, npc_price),
        npc_price=npc_price,
        buy_orders=buy_orders_needed(quantity, settings.max_units_per_buy_order),
        inventory_trips=0 if settings.claims_go_to_sacks
        else inventory_trips(quantity, stack, settings.free_inventory_slots),
    )
    base_seconds = market.forge_seconds(db, product_id)
    if base_seconds:
        profile.mayor_forge_reduction = mayor_forge_reduction(market.mayor_perks(db))
        profile.forge_base_hours = base_seconds / 3600
        profile.forge_hours = forge_hours(base_seconds, settings.quick_forge,
                                          profile.mayor_forge_reduction)
    profile.days = days
    profile.highlights = highlights(profile, settings)
    profile.flags = flags(profile, settings)
    profile.data_notes = data_notes(profile, now_ms)
    return profile


def highlights(profile, settings):
    """Unusual market states worth a look, not reasons to doubt the price.

    A wide spread in a busy market comes from a sudden move or from impatient
    traders. It may close quickly, and the weekly volume may not have traded at
    today's prices, but it is often the opportunity itself.
    """
    flip = profile.flip
    busy = min(profile.instant_buys_per_hour, profile.instant_sells_per_hour) >= BUSY_PER_HOUR
    if flip and busy and flip.return_rate > settings.wide_spread:
        return [f"Wide spread: a flip returns {pct(flip.return_rate)} in a busy market. It may "
                f"close quickly, and the weekly volume may not have traded at these prices."]
    return []


def flags(profile, settings):
    """Plain-language warnings about the market, most important first."""
    notes = []
    if profile.ask is None:
        notes.append("No sell offers: there is nothing to buy right now.")
    if profile.bid is None:
        notes.append("No buy orders: there is nothing to sell into right now.")
    if profile.flip and profile.flip.profit <= 0:
        notes.append("Outbidding the top bid and undercutting the top ask loses money after tax.")

    deviation, sigmas = profile.deviation, profile.sigmas
    if deviation is not None and sigmas is not None and abs(deviation) >= settings.spike_min_move \
            and abs(sigmas) >= settings.spike_sigmas:
        kind = "spike" if deviation > 0 else "dip"
        notes.append(f"Price {kind}: the midpoint is {pct(deviation)} against the 7-day level, "
                     f"{abs(sigmas):.1f} times its usual daily move.")

    # A thin top must differ by more than 1% and by more than one price step,
    # so the 0.1-coin step on very cheap items isn't flagged.
    summary = profile.book.summary
    if profile.ask and profile.realistic_ask and profile.realistic_ask > profile.ask * 1.01 \
            and profile.realistic_ask - profile.ask > TICK + 1e-9:
        notes.append(f"Thin top of the sell side: {summary['ask_units_top']:,} units at "
                     f"{coins(profile.ask)}. About {settings.thin_top_minutes:g} minutes of instant "
                     f"buys would lift the lowest offer to {coins(profile.realistic_ask)}.")
    if profile.bid and profile.realistic_bid and profile.realistic_bid < profile.bid * 0.99 \
            and profile.bid - profile.realistic_bid > TICK + 1e-9:
        notes.append(f"Thin top of the buy side: {summary['bid_units_top']:,} units at "
                     f"{coins(profile.bid)}. About {settings.thin_top_minutes:g} minutes of instant "
                     f"sells would drop the highest order to {coins(profile.realistic_bid)}.")

    quantity = profile.quantity
    if profile.ask and not profile.buy_now.complete:
        notes.append(f"Visible sell offers hold only {profile.buy_now.units:,} units. Buying "
                     f"{quantity:,} now would go deeper than Hypixel shows.")
    if profile.bid and not profile.sell_now.complete:
        notes.append(f"Visible buy orders absorb only {profile.sell_now.units:,} of {quantity:,} "
                     f"units if you need to sell right away.")
    if profile.buy_orders > 1:
        note = (f"Needs {profile.buy_orders:,} buy orders of up to "
                f"{settings.max_units_per_buy_order:,} units")
        if profile.buy_orders > settings.order_slots:
            note += f", more than your {settings.order_slots} order slots"
        notes.append(note + ".")
    if profile.flip and quantity * profile.flip.sell_price > settings.sell_offer_cap_coins:
        notes.append(f"Listing {quantity:,} would pass the {coins(settings.sell_offer_cap_coins)} "
                     f"limit on coins in sell offers at once.")
    return notes


def data_notes(profile, now_ms=None):
    """Warnings about missing or old data, which make other figures less certain."""
    notes = []
    if not profile.live and now_ms is not None:
        old_ms = now_ms - profile.book.snapshot_ms
        if old_ms > 2 * HOUR_MS:
            notes.append(f"Prices are {age(old_ms)} old.")
    days = profile.baseline7.days
    if days == 0:
        notes.append("No price history before today. Each daily run adds a day, and watching "
                     "the item (Settings tab, or `check`) backfills about 35 days from Skytrack.")
    elif days < 7:
        notes.append(f"Only {days} of the last 7 days have price history.")
    if profile.dense_days < 1:
        notes.append("No 5-minute history, so competition and risk figures are missing.")
    return notes
