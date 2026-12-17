"""`skyblock check`: the full picture for one item before placing an order."""

import time

from . import collect, http, hypixel, market, profile
from .collect import utc
from .fmt import coins, duration, pct, rate, units
from .settings import Settings


def run(db, text, quantity, offline=False, settings=Settings(), now_ms=None,
        fetch_json=http.fetch_json):
    """Return (profile, notes). Live prices are used but not stored."""
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    notes = []
    snapshot = None
    if not offline:
        try:
            snapshot = hypixel.parse_bazaar(fetch_json(hypixel.BAZAAR_URL))
        except collect.STEP_ERRORS as error:
            notes.append(f"Live prices failed ({error}). Using the newest stored snapshot.")
    if snapshot:
        products = [summary["product_id"] for summary in snapshot.summaries]
    else:
        latest = market.latest_snapshot_ms(db)
        if latest is None:
            raise market.UnknownProduct("No stored prices yet. Run: skyblock collect")
        products = [row[0] for row in db.execute(
            "SELECT product_id FROM book_summary WHERE snapshot_ms = ?", (latest,))]
    product_id = market.resolve(db, text, products)

    if not offline:
        # One request for this item's 5-minute history, skipped when it is fresh.
        try:
            collect.skytrack_step(db, now_ms=now_ms, fetch_json=fetch_json, force=False,
                                  product_id=product_id)
        except collect.STEP_ERRORS as error:
            notes.append(f"No 5-minute history from Skytrack: {error}.")

    book = market.snapshot_book(snapshot, product_id) if snapshot \
        else market.stored_book(db, product_id)
    return profile.build(db, book, product_id, quantity, settings, live=snapshot is not None,
                         now_ms=now_ms), notes


def render(item, settings=Settings()):
    """Text for the terminal."""
    quantity = item.quantity
    lines = [f"{item.name} ({item.product_id}), quantity {quantity:,}",
             f"Prices from {utc(item.book.snapshot_ms)} ({'live' if item.live else 'stored'})",
             "",
             "Prices"]
    if item.ask:
        bought = item.buy_now
        amount = units(quantity) if bought.complete else f"Only {units(bought.units)} are visible. They"
        lines.append(f"  Buy now:   lowest offer {coins(item.ask)}. {amount} cost "
                     f"{coins(bought.coins)} (average {coins(bought.average)}).")
    if item.bid:
        sold = item.sell_now
        amount = units(quantity) if sold.complete else f"Only {units(sold.units)} can sell. They"
        lines.append(f"  Sell now:  highest order {coins(item.bid)}. {amount} bring "
                     f"{coins(sold.coins * (1 - settings.tax_rate))} after tax.")
    if item.flip:
        flip = item.flip
        lines.append(f"  Flip at #1: buy order {coins(flip.buy_price)}, sell offer "
                     f"{coins(flip.sell_price)}: {coins(flip.profit)} per unit after "
                     f"{settings.tax_rate * 100:g}% tax ({pct(flip.return_rate, signed=False)}), "
                     f"{coins(flip.profit * quantity)} for {units(quantity)}.")

    lines += ["", "Market"]
    lines.append(f"  Trades:    {rate(item.instant_buys_per_hour)} instant buys, "
                 f"{rate(item.instant_sells_per_hour)} instant sells (7-day average).")
    lines.append(f"  Best case for {units(quantity)}: buy order fills in {duration(item.buy_order_hours)}, "
                 f"sell offer in {duration(item.sell_offer_hours)}, holding #1 throughout.")
    summary = item.book.summary
    lines.append(f"  Competition: {summary['bid_orders_1pct']:,} buy orders within 1% of the top, "
                 f"{summary['ask_orders_1pct']:,} sell offers within 1% of the top.")
    if item.bid_changes_per_hour is not None:
        lines.append(f"  Top prices changed {rate(item.bid_changes_per_hour)} (bid) and "
                     f"{rate(item.ask_changes_per_hour)} (ask) over the last 7 days. "
                     f"5-minute samples miss faster changes.")

    lines += ["", "History"]
    if item.mid and item.baseline7.mid:
        lines.append(f"  Midpoint {coins(item.mid)}: 3-day {coins(item.baseline3.mid)} "
                     f"({pct(item.mid / item.baseline3.mid - 1) if item.baseline3.mid else 'n/a'}), "
                     f"7-day {coins(item.baseline7.mid)} ({pct(item.deviation)}).")
        lines.append(f"  7-day levels: lowest offer {coins(item.baseline7.ask)}, "
                     f"highest order {coins(item.baseline7.bid)}, from {item.baseline7.days} day(s).")
    if item.volatility is not None:
        line = f"  Usual daily move: {pct(item.volatility, signed=False)}."
        if item.sigmas is not None:
            direction = "above" if item.sigmas > 0 else "below"
            line += f" Today is {abs(item.sigmas):.1f} of those {direction} the 7-day level."
        lines.append(line)

    if lines[-1] == "History":
        lines.append("  No price history before today yet.")

    lines += ["", "Risk"]
    if item.flip and item.flip.profit > 0:
        flip = item.flip
        line = f"  The profit disappears if the sell price falls {pct(flip.break_even_drop, signed=False)}."
        moves = flip.drop_moves
        if moves and moves.windows:
            line += (f" Over {item.dense_days:.0f} days of 5-minute data, the lowest offer fell that "
                     f"far within {duration(item.sell_offer_hours)} in "
                     f"{pct(moves.down_share, signed=False)} of cases.")
        lines.append(line)
    floor = item.exit
    if floor.best is not None:
        lines.append(f"  Exit floor for {units(quantity)}: {coins(floor.best)} via {floor.source}"
                     + (f" (NPC sell price {coins(item.npc_price)} each)" if item.npc_price else "")
                     + ".")
    if item.inventory_trips > 1:
        lines.append(f"  Handling: about {item.inventory_trips:,} inventory loads to claim.")

    if item.forge_hours is not None:
        reductions = f"Quick Forge {pct(settings.quick_forge, signed=False)}"
        if item.mayor_forge_reduction:
            reductions += f", mayor {pct(item.mayor_forge_reduction, signed=False)}"
        lines += ["", "Forge",
                  f"  {duration(item.forge_hours)} per item for you now "
                  f"({duration(item.forge_base_hours)} base; {reductions})."]

    if lines[-1] == "Risk":
        lines.append("  Needs both a buy order and a sell offer in the book.")

    if item.warnings:
        lines += ["", "Warnings"] + [f"  - {note}" for note in item.warnings]
    return lines
