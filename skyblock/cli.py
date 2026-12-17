"""Command line for version 2: skyblock update | check | collect | status"""

import argparse
import json
import sys
import time
from contextlib import closing
from pathlib import Path

from . import check as checker
from . import collect as collector
from . import market, store
from . import update as updater


def run_collect(db, args):
    results = collector.collect(db, skytrack_items=args.skytrack, force=args.force)
    width = max(len(result.source) for result in results)
    for result in results:
        prefix = "" if result.ok else "FAILED: "
        print(f"{result.source:<{width}}  {prefix}{result.message}")
    # Everything else can run from stored data, but a run without fresh prices is a failure.
    return 0 if results[0].ok else 1


def run_update(db, args):
    try:
        results = updater.run(db, args.workbook, offline=args.offline, force=args.force)
    except updater.WorkbookLocked as error:
        print(error, file=sys.stderr)
        return 1
    if not args.no_open:
        updater.open_file(args.workbook)
    # The workbook is built from stored data even when a source fails, but the
    # failure should stay visible: the Windows launcher pauses on a non-zero exit.
    # Skytrack problems only show on Today, or an item it doesn't track would
    # stop the launcher every day.
    core = [result for result in results if not result.source.startswith("Skytrack")]
    return 0 if all(result.ok for result in core) else 1


def run_check(db, args):
    try:
        settings, notes = updater.saved_settings(args.workbook)
        item, more = checker.run(db, " ".join(args.item), args.quantity, offline=args.offline,
                                 settings=settings)
        notes += more
    except market.UnknownProduct as error:
        print(error, file=sys.stderr)
        return 1
    for note in notes:
        print(note, file=sys.stderr)
    print("\n".join(checker.render(item, settings)))
    return 0


def run_status(db, args):
    now_ms = int(time.time() * 1000)
    print(f"Database: {args.db}")

    count, first, last = db.execute(
        "SELECT COUNT(*), MIN(snapshot_ms), MAX(snapshot_ms) FROM snapshots").fetchone()
    if count:
        products = db.execute("SELECT products FROM snapshots WHERE snapshot_ms = ?",
                              (last,)).fetchone()[0]
        depth = db.execute("SELECT COUNT(DISTINCT snapshot_ms) FROM book_levels").fetchone()[0]
        print(f"Bazaar snapshots: {count:,}, {collector.utc(first)} to {collector.utc(last)} "
              f"({collector.age(now_ms - last)} old). Latest: {products:,} products. "
              f"Full depth kept for {depth} snapshot(s).")
    else:
        print("Bazaar snapshots: none yet. Run: skyblock collect")

    for source, samples, products in db.execute(
            """SELECT source, COUNT(*), COUNT(DISTINCT product_id)
               FROM price_samples GROUP BY source ORDER BY source"""):
        print(f"Price history ({source}): {samples:,} quotes for {products:,} products")

    items, priced = db.execute(
        "SELECT COUNT(*), COUNT(npc_sell_price) FROM items").fetchone()
    print(f"Items: {items:,}, {priced:,} with an NPC sell price")
    kinds = dict(db.execute("SELECT kind, COUNT(*) FROM recipes GROUP BY kind").fetchall())
    print(f"Recipes: {kinds.get('forge', 0):,} Forge, {kinds.get('crafting', 0):,} crafting")

    mayor = db.execute("SELECT * FROM mayors ORDER BY observed_ms DESC LIMIT 1").fetchone()
    if mayor:
        print(f"Mayor: {mayor['mayor']}"
              + (f", minister {mayor['minister']}" if mayor["minister"] else "")
              + f" (seen {collector.age(now_ms - mayor['observed_ms'])} ago)")
        for perk in json.loads(mayor["perks"]):
            print(f"  {perk['name']}: {perk['description']}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="skyblock", description=__doc__)
    parser.add_argument("--db", type=Path, default=store.DEFAULT_PATH,
                        help="SQLite file (default: skyblock.sqlite3 in the project folder)")
    commands = parser.add_subparsers(dest="command", required=True)

    update = commands.add_parser("update", help="fetch data, rebuild the workbook and open it")
    update.add_argument("--workbook", type=Path, default=updater.DEFAULT_PATH,
                        help="the workbook to rebuild (default: outputs/Skyblock.xlsx)")
    update.add_argument("--offline", action="store_true",
                        help="rebuild from stored data without any network requests")
    update.add_argument("--force", action="store_true",
                        help="refetch items, recipes and history even if they are fresh")
    update.add_argument("--no-open", action="store_true", help="don't open the workbook afterwards")
    update.set_defaults(run=run_update)

    collect = commands.add_parser("collect", help="fetch prices, items, mayor and recipes")
    collect.add_argument("--skytrack", nargs="+", default=[], metavar="PRODUCT_ID",
                         help="also fetch about 35 days of 5-minute price history for these items")
    collect.add_argument("--force", action="store_true",
                         help="refetch items, recipes and history even if they are fresh")
    collect.set_defaults(run=run_collect)

    check = commands.add_parser("check", help="the full picture for one item, with live prices")
    check.add_argument("item", nargs="+", help="product ID or name, e.g. PERFECT_RUBY_GEM or perfect ruby")
    check.add_argument("-q", "--quantity", type=int, default=1, help="units you plan to trade")
    check.add_argument("--offline", action="store_true",
                       help="use the newest stored snapshot and skip all network requests")
    check.add_argument("--workbook", type=Path, default=updater.DEFAULT_PATH,
                       help="read Settings from this workbook (default: outputs/Skyblock.xlsx)")
    check.set_defaults(run=run_check)

    status = commands.add_parser("status", help="show what the database holds")
    status.set_defaults(run=run_status)

    args = parser.parse_args(argv)
    if args.command == "check" and args.quantity < 1:
        parser.error("--quantity must be at least 1")
    try:
        with closing(store.connect(args.db)) as db:
            return args.run(db, args)
    except (OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
