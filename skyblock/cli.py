"""Command line for version 2: skyblock update | check | collect | status | site | vault | heartbeat"""

import argparse
import json
import os
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import check as checker
from . import collect as collector
from . import config, heartbeat, market, store, vault, website
from .workbook import Inputs
from . import update as updater


def run_collect(db, args):
    watched, problems = [], []
    if args.settings:
        _, watched, problems = config.load(args.settings)
    results = collector.collect(db, skytrack_items=args.skytrack, force=args.force)
    latest = market.latest_snapshot_ms(db)
    if watched and latest is not None:
        # Watched items are resolved against the fresh prices, then their history fetched.
        products = [row[0] for row in db.execute(
            "SELECT product_id FROM book_summary WHERE snapshot_ms = ?", (latest,))]
        resolved, more = updater.resolve_watched(db, watched, products)
        problems += more
        already = {item.strip().upper() for item in args.skytrack}
        ids = [product for _, product in resolved if product and product not in already]
        results += collector.collect(db, skytrack_items=ids, force=args.force, core=False)
    width = max(len(result.source) for result in results)
    for result in results:
        prefix = "" if result.ok else "FAILED: "
        print(f"{result.source:<{width}}  {prefix}{result.message}")
    for problem in problems:
        print(f"Warning: {problem}")
    # Everything else can run from stored data, but a run without fresh prices is a failure.
    return 0 if results[0].ok else 1


def run_site(db, args):
    if market.latest_snapshot_ms(db) is None:
        print("Error: no Bazaar prices are stored yet, so there is nothing to build.", file=sys.stderr)
        return 1
    raw, watched, problems = config.read(args.settings)
    now_ms = int(time.time() * 1000)
    report = updater.build_report(db, Inputs(settings=raw, watched=watched), [], now_ms)
    report.problems[:0] = problems
    # The page's Quick Forge switch shows the Forge figures both ways.
    without = None
    if report.settings.quick_forge > 0:
        without = updater.build_report(db, Inputs(settings={**raw, "quick_forge": 0},
                                                  watched=watched), [], now_ms)
    try:
        sizes = website.build(report, args.out, os.environ.get(website.PASSWORD_ENV), without)
    except website.SiteError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"Site written to {args.out}: " + ", ".join(f"{name} {size / 1e3:,.0f} kB"
                                                     for name, size in sizes.items()))
    for problem in report.problems:
        print(f"Warning: {problem}")
    return 0


def run_vault(args):
    try:
        key = vault.key_from_env()
        if args.action == "pack":
            size = vault.pack(args.db, args.file, key)
            print(f"Packed {args.db.name} into {args.file.name} ({size / 1e6:.1f} MB)")
        else:
            size = vault.unpack(args.file, args.db, key)
            print(f"Unpacked {args.file.name} into {args.db.name} ({size / 1e6:.1f} MB)")
    except vault.VaultError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


def run_heartbeat(args):
    text = args.file.read_text(encoding="utf-8")
    updated, changed = heartbeat.refresh(text, datetime.now(timezone.utc).date())
    if changed:
        args.file.write_text(updated, encoding="utf-8")
    print("Heartbeat updated" if changed else "Heartbeat is less than a week old")
    return 0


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
    collect.add_argument("--settings", type=Path, metavar="FILE",
                         help="also fetch history for the watched items in this settings file "
                              "(settings.toml in the GitHub job)")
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

    site = commands.add_parser("site", help="build the password-protected website into a folder, "
                                             "with the password in SITE_PASSWORD")
    site.add_argument("out", type=Path, help="the folder to write, e.g. _site")
    site.add_argument("--settings", type=Path, default=config.DEFAULT_PATH,
                      help="settings file (default: settings.toml in the project folder)")
    site.set_defaults(run=run_site)

    packer = commands.add_parser("vault", help="encrypt or decrypt the database file with the "
                                               "key in DB_KEY (used by the GitHub job)")
    packer.add_argument("action", choices=["pack", "unpack"],
                        help="pack: --db into FILE; unpack: FILE into --db")
    packer.add_argument("file", type=Path, help="the encrypted file")
    packer.set_defaults(run=run_vault, needs_db=False)

    beat = commands.add_parser("heartbeat", help="update the README's weekly heartbeat line "
                                                 "(used by the GitHub job)")
    beat.add_argument("file", type=Path, nargs="?", default=Path("README.md"))
    beat.set_defaults(run=run_heartbeat, needs_db=False)

    args = parser.parse_args(argv)
    if args.command == "check" and args.quantity < 1:
        parser.error("--quantity must be at least 1")
    if not getattr(args, "needs_db", True):
        try:
            return args.run(args)
        except OSError as error:
            print(f"Error: {error}", file=sys.stderr)
            return 1
    try:
        with closing(store.connect(args.db)) as db:
            return args.run(db, args)
    except (OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
