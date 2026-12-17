"""Collect Hypixel Bazaar snapshots and screen manual buy-order flips."""

import argparse
import csv
import json
import math
import sqlite3
import statistics
import sys
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from session_plan import Session, plan_session

API_URL = "https://api.hypixel.net/v2/skyblock/bazaar"
SKYTRACK_URL = "https://skytrack.twango.dev/data/items/"
DEFAULT_DB = Path(__file__).with_name("bazaar.sqlite3")

SCHEMA = """
CREATE TABLE IF NOT EXISTS bazaar_daily (
    day_utc TEXT NOT NULL,
    product_id TEXT NOT NULL,
    snapshot_ms INTEGER NOT NULL,
    instant_buy_price REAL,
    instant_sell_price REAL,
    instant_buy_quantity INTEGER NOT NULL,
    instant_sell_quantity INTEGER NOT NULL,
    instant_buy_volume_7d INTEGER NOT NULL,
    instant_sell_volume_7d INTEGER NOT NULL,
    PRIMARY KEY (day_utc, product_id)
) WITHOUT ROWID;
"""

BASELINES = """
SELECT product_id,
       AVG(instant_sell_price) AS entry_reference,
       AVG(instant_buy_price) AS offer_reference,
       COUNT(CASE WHEN instant_buy_price IS NOT NULL
                       AND instant_sell_price IS NOT NULL THEN 1 END) AS days
FROM bazaar_daily
WHERE day_utc >= date(?, '-7 days') AND day_utc < ?
  AND instant_buy_price IS NOT NULL AND instant_sell_price IS NOT NULL
GROUP BY product_id
"""


def fetch_json(url):
    request = Request(url, headers={"User-Agent": "SkyblockBazaarLocal/1.0"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_snapshot():
    return fetch_json(API_URL)


def timestamp(snapshot_ms):
    return datetime.fromtimestamp(snapshot_ms / 1000, tz=timezone.utc)


def best_level(summary, choose_price):
    for order in summary:
        price = order["pricePerUnit"]
        amount = order["amount"]
        if not math.isfinite(price) or price <= 0 or type(amount) is not int or amount <= 0:
            raise ValueError("Invalid price or quantity in the Bazaar order book")
    if not summary:
        return None, 0
    best = choose_price(order["pricePerUnit"] for order in summary)
    quantity = sum(order["amount"] for order in summary if order["pricePerUnit"] == best)
    return best, quantity


def snapshot_rows(payload):
    if payload.get("success") is not True or not payload.get("products"):
        raise ValueError("Hypixel response did not contain a successful Bazaar snapshot")
    snapshot_ms = payload["lastUpdated"]
    if type(snapshot_ms) is not int or not 0 < snapshot_ms <= 253402300799000:
        raise ValueError("Invalid Hypixel snapshot timestamp")
    day = timestamp(snapshot_ms).date().isoformat()
    rows = []
    for product_id, product in payload["products"].items():
        ask, ask_quantity = best_level(product["buy_summary"], min)
        bid, bid_quantity = best_level(product["sell_summary"], max)
        status = product["quick_status"]
        buy_volume = status["buyMovingWeek"]
        sell_volume = status["sellMovingWeek"]
        if any(type(volume) is not int or volume < 0 for volume in (buy_volume, sell_volume)):
            raise ValueError(f"Invalid weekly volume for {product_id}")
        rows.append((day, product_id, snapshot_ms, ask, bid, ask_quantity, bid_quantity,
                     buy_volume, sell_volume))
    return day, rows


def store_snapshot(db, day, rows):
    # Replace the entire day atomically, including products removed in a later snapshot.
    with db:
        db.execute("BEGIN IMMEDIATE")
        stored_ms = db.execute(
            "SELECT MAX(snapshot_ms) FROM bazaar_daily WHERE day_utc = ?", (day,)
        ).fetchone()[0]
        if stored_ms is not None and stored_ms >= rows[0][2]:
            return False
        db.execute("DELETE FROM bazaar_daily WHERE day_utc = ?", (day,))
        db.executemany("INSERT INTO bazaar_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return True


def collect(db, args):
    if args.input:
        with args.input.open(encoding="utf-8") as file:
            payload = json.load(file)
    else:
        payload = fetch_snapshot()
    day, rows = snapshot_rows(payload)
    if store_snapshot(db, day, rows):
        print(f"Saved {len(rows):,} products from {timestamp(rows[0][2]).isoformat()}.")
    else:
        print(f"Already have an equally recent or newer snapshot for {day} UTC.")


def flip_candidate(row, baseline, args):
    _, product, _, ask, bid, ask_size, bid_size, buy_volume, sell_volume = row
    if ask is None or bid is None or min(buy_volume, sell_volume) == 0:
        return None
    if baseline is None and not args.allow_short_history:
        return None
    days = baseline["days"] if baseline else 0
    if days < 7 and not args.allow_short_history:
        return None

    # Improve each visible quote by the Bazaar's 0.1-coin increment.
    entry = (round(bid * 10) + 1) / 10
    offer = (round(ask * 10) - 1) / 10
    net_per_item = offer * (1 - args.tax_pct / 100) - entry
    if net_per_item <= 0:
        return None

    entry_reference = baseline["entry_reference"] if baseline else None
    offer_reference = baseline["offer_reference"] if baseline else None
    if baseline:
        if entry > entry_reference * (1 + args.max_entry_premium_pct / 100):
            return None
        if min(offer, offer_reference) * (1 - args.tax_pct / 100) <= entry:
            return None

    # Cap the batch by a share of the slower side's implied daily activity.
    volume_cap = math.floor(min(buy_volume, sell_volume) / 7 * args.max_daily_share_pct / 100)
    units = min(volume_cap, math.floor(args.budget / entry))
    if units < 1:
        return None

    return {
        "product_id": product,
        "units": units,
        "buy_order_price": entry,
        "sell_offer_price": offer,
        "coins_committed": round(units * entry, 2),
        "estimated_net_coins": round(units * net_per_item, 2),
        "return_pct": round(net_per_item / entry * 100, 2),
        "instant_buy_volume_7d": buy_volume,
        "instant_sell_volume_7d": sell_volume,
        "best_existing_sell_offer_quantity": ask_size,
        "best_existing_buy_order_quantity": bid_size,
        "mean_instant_sell_price": round(entry_reference, 2) if baseline else None,
        "mean_instant_buy_price": round(offer_reference, 2) if baseline else None,
        "history_days": days,
    }


def rank(db, args):
    if args.live:
        day, rows = snapshot_rows(fetch_snapshot())
    else:
        day = db.execute("SELECT MAX(day_utc) FROM bazaar_daily").fetchone()[0]
        if day is None:
            print("No stored snapshot. Run collect first or use rank --live.", file=sys.stderr)
            return
        rows = db.execute(
            "SELECT * FROM bazaar_daily WHERE day_utc = ?", (day,)
        ).fetchall()

    baselines = {row["product_id"]: row for row in db.execute(BASELINES, (day, day))}
    selected_products = {product.upper() for product in args.item}
    candidates = []
    for row in rows:
        if selected_products and row[1] not in selected_products:
            continue
        candidate = flip_candidate(row, baselines.get(row[1]), args)
        if candidate:
            candidates.append(candidate)
    candidates.sort(key=lambda result: (-result["estimated_net_coins"], result["product_id"]))

    source_time = timestamp(rows[0][2])
    age_hours = (datetime.now(timezone.utc) - source_time).total_seconds() / 3600
    print(f"Snapshot {source_time.isoformat()} ({max(0, age_hours):.2f} hours old).",
          file=sys.stderr)
    print(f"{len(candidates):,} candidates under the selected filters.", file=sys.stderr)
    if not candidates:
        if not args.allow_short_history and not any(row["days"] == 7 for row in baselines.values()):
            print("Ranking requires seven prior UTC days with both quotes. "
                  "Use --allow-short-history for a preliminary screen.", file=sys.stderr)
        return
    if args.session_minutes is not None:
        rank_session(candidates, args)
        return
    writer = csv.DictWriter(sys.stdout, fieldnames=list(candidates[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(candidates[:args.limit])


def rank_session(candidates, args):
    session = Session(
        checks=args.session_minutes // args.check_minutes,
        check_minutes=args.check_minutes,
        order_slots=args.order_slots,
        max_actions=args.max_actions,
        buy_fill_share=(args.buy_fill_share_pct or args.fill_share_pct) / 100,
        sell_fill_share=(args.sell_fill_share_pct or args.fill_share_pct) / 100,
        slow_multiplier=args.slow_fill_pct / 100,
        tax_rate=args.tax_pct / 100,
        scenario=args.plan_for,
    )
    print(f"Assumed share of market flow: {session.buy_fill_share:.2%} buy, "
          f"{session.sell_fill_share:.2%} sell. Slow fills use "
          f"{session.slow_multiplier:.0%} of each rate.", file=sys.stderr)
    budget_ticks = int(Decimal(str(args.budget)) * 10)
    positions, single_item = plan_session(candidates, budget_ticks, session)
    if not positions:
        print("No full buy-and-sell cycle fits these session settings.", file=sys.stderr)
        return
    capital = sum(position.capital_ticks for position in positions) / 10
    actions = sum(position.actions for position in positions)
    typical = sum(position.profit(session.checks, "typical") for position in positions)
    slow = sum(position.profit(session.checks, "slow") for position in positions)
    print(f"Session plan ({session.scenario} fills): {len(positions)} item positions, "
          f"{capital:,.1f}/{args.budget:,.1f} coins reserved, "
          f"{actions}/{args.max_actions} management steps.", file=sys.stderr)
    print(f"Modeled net profit from completed cycles: {typical:,.0f} typical, "
          f"{slow:,.0f} slow.", file=sys.stderr)
    print(f"Best single item ({single_item.product_id}, {single_item.units:,} units per cycle, "
          f"{single_item.capital_ticks / 10:,.1f} coins reserved): "
          f"{single_item.profit(session.checks, 'typical'):,.0f} typical, "
          f"{single_item.profit(session.checks, 'slow'):,.0f} slow.", file=sys.stderr)
    if any(position.history_days < 7 for position in positions):
        print("Some selected items have fewer than seven days of price history.", file=sys.stderr)

    results = []
    for position in positions:
        slow_cycles = position.cycles(session.checks, "slow")
        may_be_open = (
            slow_cycles < position.planned_cycles
            and slow_cycles * position.slow_cycle_checks < session.checks
        )
        results.append({
            "product_id": position.product_id,
            "units_per_cycle": position.units,
            "buy_order_price": position.buy_order_price,
            "sell_offer_price": position.sell_offer_price,
            "coins_reserved": position.capital_ticks / 10,
            "planned_management_steps": position.actions,
            "typical_cycle_minutes": position.typical_cycle_checks * session.check_minutes,
            "slow_cycle_minutes": position.slow_cycle_checks * session.check_minutes,
            "typical_completed_cycles": position.cycles(session.checks, "typical"),
            "slow_completed_cycles": slow_cycles,
            "typical_net_coins": position.profit(session.checks, "typical"),
            "slow_net_coins": position.profit(session.checks, "slow"),
            "slow_capital_in_incomplete_cycle": position.capital_ticks / 10 if may_be_open else 0,
            "history_days": position.history_days,
            "typical_buy_minutes": position.typical_buy_checks * session.check_minutes,
            "typical_sell_minutes": position.typical_sell_checks * session.check_minutes,
            "slow_buy_minutes": position.slow_buy_checks * session.check_minutes,
            "slow_sell_minutes": position.slow_sell_checks * session.check_minutes,
        })
    write_csv(results)


def local_prices(db, product, days):
    rows = db.execute(
        """SELECT day_utc, instant_buy_price, instant_sell_price
           FROM bazaar_daily
           WHERE product_id = ?
             AND day_utc > date((SELECT MAX(day_utc) FROM bazaar_daily), ?)
           ORDER BY day_utc""",
        (product, f"-{days} days"),
    )
    return {date.fromisoformat(day): [(ask, bid)] for day, ask, bid in rows}


def skytrack_samples(product, days):
    slug = quote(product.lower().replace("_", "-").replace(":", "."), safe="")
    payload = fetch_json(f"{SKYTRACK_URL}{slug}.json")
    midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = (midnight - timedelta(days=days)).timestamp()
    end = midnight.timestamp()
    return [(seconds, ask, bid) for seconds, ask, bid in payload["bazaar"]["raw"]
            if start <= seconds < end]


def skytrack_prices(product, days):
    samples = {}
    for seconds, ask, bid in skytrack_samples(product, days):
        day = datetime.fromtimestamp(seconds, tz=timezone.utc).date()
        samples.setdefault(day, []).append((ask, bid))
    return samples


def valid_quote(ask, bid):
    return ask is not None and bid is not None and 0 < bid <= ask and math.isfinite(ask)


def price_change(current, previous):
    if current is None or previous is None:
        return None
    return (current - previous) / previous * 100


def daily_prices(samples):
    results = []
    previous_day = None
    previous_mid = previous_bid = None
    for day, quotes in sorted(samples.items()):
        # Compare matched quotes so both sides represent the same observations.
        paired = [(ask, bid) for ask, bid in quotes if valid_quote(ask, bid)]
        mids = [(ask + bid) / 2 for ask, bid in paired]
        ask = statistics.median(price for price, _ in paired) if paired else None
        bid = statistics.median(price for _, price in paired) if paired else None
        mid = statistics.median(mids) if mids else None
        consecutive = previous_day is not None and day - previous_day == timedelta(days=1)
        results.append({
            "day_utc": day.isoformat(),
            "paired_samples": len(paired),
            "instant_buy_price": ask,
            "instant_sell_price": bid,
            "midpoint_price": mid,
            "midpoint_change_pct": price_change(mid, previous_mid) if consecutive else None,
            "instant_sell_change_pct": price_change(bid, previous_bid) if consecutive else None,
            "sampled_intraday_midpoint_range_pct": (
                price_change(max(mids), min(mids)) if len(mids) > 1 else None
            ),
        })
        previous_day, previous_mid, previous_bid = day, mid, bid
    return results


def history(db, args):
    product = args.product.strip().upper()
    if args.source == "skytrack":
        samples = skytrack_prices(product, args.days)
    else:
        samples = local_prices(db, product, args.days)
    results = daily_prices(samples)
    print(f"{product} | {args.source} | {len(results)} UTC days of quotes", file=sys.stderr)
    if not results:
        return
    for label, field in (("Midpoint", "midpoint_change_pct"),
                         ("Instant sell", "instant_sell_change_pct")):
        returns = [row[field] for row in results if row[field] is not None]
        if len(returns) < 2:
            print(f"{label} volatility needs at least two consecutive-day changes.",
                  file=sys.stderr)
            continue
        large_moves = sum(abs(change) >= args.move_pct for change in returns)
        print(f"{label} daily volatility: {statistics.stdev(returns):.2f}% | "
              f"moves of at least {args.move_pct:g}%: {large_moves}/{len(returns)} | "
              f"daily moves ranged from {min(returns):+.2f}% to {max(returns):+.2f}%",
              file=sys.stderr)
    write_csv(results)


def intraday_changes(samples, minutes):
    interval = minutes * 60
    closes = {}
    for seconds, ask, bid in sorted(samples, key=lambda sample: sample[0]):
        if valid_quote(ask, bid):
            closes[seconds // interval] = (seconds, (ask + bid) / 2, bid)

    results = []
    for bucket, (sample_time, mid, bid) in closes.items():
        previous = closes.get(bucket - 1)
        if previous is None:
            continue
        previous_time, previous_mid, previous_bid = previous
        results.append({
            "interval_end_utc": datetime.fromtimestamp((bucket + 1) * interval, timezone.utc).isoformat(),
            "minutes_between_quotes": (sample_time - previous_time) / 60,
            "midpoint_price": mid,
            "instant_sell_price": bid,
            "midpoint_change_pct": price_change(mid, previous_mid),
            "instant_sell_change_pct": price_change(bid, previous_bid),
        })
    return results


def intraday(_db, args):
    product = args.product.strip().upper()
    results = intraday_changes(skytrack_samples(product, args.days), args.minutes)
    expected = args.days * 24 * 60 // args.minutes - 1
    print(f"{product} | Skytrack | {args.minutes}-minute intervals | "
          f"{len(results):,}/{expected:,} comparable intervals across "
          f"{args.days} completed UTC days", file=sys.stderr)
    if not results:
        return
    for label, field in (("Midpoint", "midpoint_change_pct"),
                         ("Instant sell", "instant_sell_change_pct")):
        returns = [row[field] for row in results]
        rises = sum(change >= args.move_pct for change in returns)
        drops = sum(change <= -args.move_pct for change in returns)
        median_move = statistics.median(abs(change) for change in returns)
        print(f"{label} moves of at least {args.move_pct:g}%: "
              f"{rises + drops:,}/{len(returns):,} ({(rises + drops) / len(returns):.1%}), "
              f"{rises:,} up and {drops:,} down | "
              f"median absolute move {median_move:.2f}%", file=sys.stderr)
    write_csv(results)


def write_csv(results):
    writer = csv.DictWriter(sys.stdout, fieldnames=list(results[0]), lineterminator="\n")
    writer.writeheader()
    for row in results:
        writer.writerow({name: round(value, 4) if isinstance(value, float) else value
                         for name, value in row.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="path to the SQLite file")
    commands = parser.add_subparsers(dest="command", required=True)
    collector = commands.add_parser("collect", help="save a full-market daily snapshot")
    collector.add_argument("--input", type=Path, help="read a saved Hypixel API response")
    collector.set_defaults(run=collect)

    ranker = commands.add_parser("rank", help="stream estimated flip candidates as CSV")
    ranker.add_argument("--budget", type=float, required=True,
                        help="session bankroll, or maximum per position for a single-flip ranking")
    ranker.add_argument("--tax-pct", type=float, default=1.25)
    ranker.add_argument("--max-daily-share-pct", type=float, default=1.0)
    ranker.add_argument("--max-entry-premium-pct", type=float, default=5.0)
    ranker.add_argument("--limit", type=int, default=20)
    ranker.add_argument("--item", action="append", default=[], metavar="PRODUCT",
                        help="include this product in the ranking; repeat to compare several")
    ranker.add_argument("--live", action="store_true", help="fetch fresh quotes for this ranking")
    ranker.add_argument("--allow-short-history", action="store_true")
    ranker.add_argument("--session-minutes", type=int, help="plan repeated flips over a play session")
    ranker.add_argument("--check-minutes", type=int, default=15, help="time between order checks")
    ranker.add_argument("--order-slots", type=int, default=4, help="maximum simultaneous positions")
    ranker.add_argument("--max-actions", type=int, default=24, help="session order-management steps")
    ranker.add_argument("--fill-share-pct", type=float, default=1.0,
                        help="assumed share of each side's volume captured in a typical fill")
    ranker.add_argument("--buy-fill-share-pct", type=float,
                        help="session override for the share of instant sells filling your buy order")
    ranker.add_argument("--sell-fill-share-pct", type=float,
                        help="session override for the share of instant buys filling your sell offer")
    ranker.add_argument("--slow-fill-pct", type=float, default=50.0,
                        help="slow fill rate as a percentage of the typical rate")
    ranker.add_argument("--plan-for", choices=("typical", "slow"), default="typical",
                        help="fill scenario used to size and allocate the session plan")
    ranker.set_defaults(run=rank)

    historian = commands.add_parser("history", help="show daily prices and volatility for an item")
    historian.add_argument("product", help="Bazaar product ID, such as ENCHANTED_DIAMOND")
    historian.add_argument("--source", choices=("local", "skytrack"), default="local")
    historian.add_argument("--days", type=int, default=30)
    historian.add_argument("--move-pct", type=float, default=8, help="size of move to count")
    historian.set_defaults(run=history)

    intraday_parser = commands.add_parser("intraday", help="count short-term quote moves for an item")
    intraday_parser.add_argument("product", help="Bazaar product ID, such as ENCHANTED_DIAMOND")
    intraday_parser.add_argument("--minutes", type=int, choices=(5, 15, 30, 60), default=15)
    intraday_parser.add_argument("--days", type=int, default=7)
    intraday_parser.add_argument("--move-pct", type=float, default=2, help="size of move to count")
    intraday_parser.set_defaults(run=intraday)

    args = parser.parse_args()
    if args.command == "rank":
        if not math.isfinite(args.budget) or args.budget <= 0:
            parser.error("--budget must be finite and positive")
        if not 0 <= args.tax_pct < 100:
            parser.error("--tax-pct must be at least 0 and below 100")
        if not 0 < args.max_daily_share_pct <= 100:
            parser.error("--max-daily-share-pct must be above 0 and at most 100")
        if not math.isfinite(args.max_entry_premium_pct) or args.max_entry_premium_pct < 0:
            parser.error("--max-entry-premium-pct must be finite and nonnegative")
        if args.limit < 1:
            parser.error("--limit must be positive")
        side_overrides = (args.buy_fill_share_pct, args.sell_fill_share_pct)
        if args.session_minutes is None and any(rate is not None for rate in side_overrides):
            parser.error("side-specific fill percentages require --session-minutes")
        if args.session_minutes is not None:
            if args.check_minutes < 1 or args.session_minutes < 2 * args.check_minutes:
                parser.error("a session must allow at least two checks, at least one minute apart")
            if args.order_slots < 1 or args.max_actions < 3:
                parser.error("a session needs at least one order slot and three management steps")
            rates = (args.fill_share_pct, args.slow_fill_pct, *side_overrides)
            if any(rate is not None and not 0.01 <= rate <= 100 for rate in rates):
                parser.error("session fill percentages must be between 0.01 and 100")
    uses_skytrack = args.command == "intraday" or (
        args.command == "history" and args.source == "skytrack"
    )
    if args.command in ("history", "intraday"):
        if args.days < 1 or (uses_skytrack and args.days > 34):
            parser.error("--days must be positive and at most 34 for Skytrack")
        if not math.isfinite(args.move_pct) or args.move_pct <= 0:
            parser.error("--move-pct must be finite and positive")

    try:
        if uses_skytrack:
            args.run(None, args)
        else:
            with closing(sqlite3.connect(args.db)) as db:
                db.row_factory = sqlite3.Row
                db.executescript(SCHEMA)
                args.run(db, args)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
