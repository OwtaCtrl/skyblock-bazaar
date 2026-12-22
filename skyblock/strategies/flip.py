"""Flips: buy with a buy order at #1, sell with a sell offer at #1.

Active flips repeat within a session. They are ranked by hourly profit
capacity: profit per unit times the units per hour on the slower side. That is
what someone holding #1 on both sides could make per hour with no
competition. The competition details show how far reality may fall short.

Patient flips are single units of valuable items, held for days. They are
ranked by profit per unit at a conservative exit: the lowest of today's offer
and the 3-day and 7-day offer levels. The row says the highest bid that still
clears your minimum profit at that exit.
"""

from ..book import undercut
from ..fmt import coins, duration
from . import Row, ranked, warnings


def active(profiles, settings, limit=None):
    rows = []
    for p in profiles.values():
        flip = p.flip
        slower = min(p.instant_buys_per_hour, p.instant_sells_per_hour)
        if not flip or flip.profit <= 0 or slower <= 0 or flip.return_rate < settings.min_return:
            continue
        round_trip = 1 / p.instant_sells_per_hour + 1 / p.instant_buys_per_hour
        if round_trip > settings.active_max_hours:
            continue
        summary = p.book.summary
        rows.append(Row(
            action=f"Flip {p.name}",
            product_id=p.product_id,
            rank=flip.profit * slower,
            profit=flip.profit,
            capital=flip.buy_price * slower,
            hours=round_trip,
            flow=slower,
            deviation=p.deviation,
            risk=flip.break_even_drop,
            warnings=warnings(p),
            flagged=bool(p.flags),
            highlight=bool(p.highlights),
            reason=f"Buy order at {coins(flip.buy_price)}, sell offer at "
                   f"{coins(flip.sell_price)}. Up to {slower:,.0f} units an hour trade on the "
                   f"slower side.",
            details={
                "Buy order": flip.buy_price,
                "Sell offer": flip.sell_price,
                "Return": flip.return_rate,
                "Instant buys/h": p.instant_buys_per_hour,
                "Instant sells/h": p.instant_sells_per_hour,
                "Offers within 1%": summary["ask_orders_1pct"],
                "Orders within 1%": summary["bid_orders_1pct"],
                "Offer changes/h": p.ask_changes_per_hour,
                "Order changes/h": p.bid_changes_per_hour,
            }))
    return ranked(rows, limit)


def conservative_exit(p):
    """The lowest of today's undercut offer and the 3-day and 7-day offer levels."""
    candidates = [undercut(p.ask)] if p.ask else []
    candidates += [level for level in (p.baseline3.ask, p.baseline7.ask) if level]
    return min(candidates) if candidates else None


def patient(profiles, settings, limit=None):
    rows = []
    for p in profiles.values():
        exit_price = conservative_exit(p)
        if not exit_price or not p.flip:
            continue
        net_exit = exit_price * (1 - settings.tax_rate)
        buy_price = p.flip.buy_price
        profit = net_exit - buy_price
        if profit < settings.patient_min_profit:
            continue
        max_bid = net_exit - settings.patient_min_profit
        buys, sells = p.instant_buys_per_hour, p.instant_sells_per_hour
        if not buys or not sells:
            continue   # nothing traded on one side all week
        hours = 1 / sells + 1 / buys
        notes = warnings(p)
        if not p.baseline7.days:
            notes[-1] = "No price history, so the exit is today's offer alone."
        listable = int(settings.sell_offer_cap_coins // exit_price)
        summary = p.book.summary
        rows.append(Row(
            action=f"Bid up to {coins(max_bid)} for {p.name}",
            product_id=p.product_id,
            rank=profit,
            profit=profit,
            capital=buy_price,
            hours=hours,
            flow=min(buys, sells),
            deviation=p.deviation,
            risk=1 - buy_price / net_exit,
            warnings=notes,
            flagged=bool(p.flags),
            highlight=bool(p.highlights),
            reason=f"Buy order at {coins(buy_price)} now; sell around {coins(exit_price)}, the "
                   f"lowest recent offer level. Best case {duration(hours)} to buy and "
                   f"sell one unit.",
            details={
                "Highest bid": max_bid,
                "Buy order now": buy_price,
                "Conservative exit": exit_price,
                "Offer now": p.ask,
                "3-day offer": p.baseline3.ask,
                "7-day offer": p.baseline7.ask,
                "Days of history": p.baseline7.days,
                "Units under the sell-offer limit": listable,
                "Instant buys/h": buys,
                "Instant sells/h": sells,
                "Offers within 1%": summary["ask_orders_1pct"],
                "Orders within 1%": summary["bid_orders_1pct"],
            }))
    return ranked(rows, limit)
