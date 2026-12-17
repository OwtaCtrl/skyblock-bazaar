"""`skyblock update`: read the workbook's inputs, fetch data, rebuild the workbook and open it."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import collect, http, market, profile, store, workbook
from .rules import mayor_forge_reduction
from .strategies import plans
from .settings import DEFAULT_WATCHED, Settings, parse

DEFAULT_PATH = store.DEFAULT_PATH.parent / "outputs" / "Skyblock.xlsx"


class WorkbookLocked(RuntimeError):
    pass


def lock_files(path):
    """Lock files LibreOffice and Excel leave next to a workbook they have open."""
    candidates = [path.with_name(f".~lock.{path.name}#"), path.with_name(f"~${path.name}")]
    return [candidate for candidate in candidates if candidate.exists()]


def backup_path(path):
    return path.with_name(f"{path.stem} (previous){path.suffix}")


def locked_message(path, lock=None):
    message = (f"{path.name} is open. Save your changes, close it, and run update again. "
               f"Your Settings are read from the saved file.")
    if lock:
        message += (f" If it isn't open anywhere, a crash left a lock file behind: "
                    f"delete {lock} and try again.")
    return message


def read_inputs(path):
    """The user's inputs from the existing workbook, or defaults if there is none."""
    if not path.exists():
        return workbook.Inputs()
    try:
        return workbook.read_inputs(path)
    except Exception as error:  # openpyxl raises many types for damaged files
        raise RuntimeError(
            f"Couldn't read your Settings from {path} ({error}). Fix the file, or move it "
            f"away to start again with default settings.") from error


def saved_settings(path=DEFAULT_PATH):
    """(settings, notes) from the workbook as last saved, for commands that only read it.

    The saved file is read even while the workbook is open; unsaved edits aren't seen.
    """
    path = Path(path)
    if not path.exists():
        return Settings(), []
    try:
        values, problems = parse(workbook.read_inputs(path).settings)
    except Exception as error:  # openpyxl raises many types for damaged files
        return Settings(), [f"Couldn't read Settings from {path} ({error}). Using the defaults."]
    return values, problems


def resolve_watched(db, texts, products):
    """[(text, product ID or None)] and a problem for each one that wasn't found."""
    resolved, problems = [], []
    for text in texts:
        try:
            resolved.append((text, market.resolve(db, text, products)))
        except market.UnknownProduct as error:
            resolved.append((text, None))
            problems.append(f"Watched items: {error}.")
    return resolved, problems


def sources(db):
    """{source: (fetched_ms, version)}, with Skytrack entries as 'skytrack:PRODUCT_ID'."""
    found = {}
    for row in db.execute("SELECT source, key, version, fetched_ms FROM source_state"):
        name = f"{row['source']}:{row['key']}" if row["key"] else row["source"]
        found[name] = (row["fetched_ms"], row["version"])
    mayor = db.execute("SELECT MAX(observed_ms) FROM mayors").fetchone()[0]
    if mayor:
        found["mayor"] = (mayor, None)
    return found


def latest_mayor(db):
    row = db.execute("SELECT * FROM mayors ORDER BY observed_ms DESC LIMIT 1").fetchone()
    if row is None:
        return None
    return {"mayor": row["mayor"], "minister": row["minister"], "perks": json.loads(row["perks"]),
            "current_election": json.loads(row["current_election"])
            if row["current_election"] else None}


def recipe_rows(db):
    return db.execute(
        """SELECT r.recipe_id, r.output_id, r.kind, r.output_count, r.duration_s, r.requirement,
                  i.input_id, i.count
           FROM recipes r JOIN recipe_inputs i USING (recipe_id)
           ORDER BY r.kind, r.output_id, r.recipe_id, i.input_id""").fetchall()


def build_report(db, inputs, results, now_ms):
    settings, problems = parse(inputs.settings)
    latest = market.latest_snapshot_ms(db)
    products = [row[0] for row in db.execute(
        "SELECT product_id FROM book_summary WHERE snapshot_ms = ?", (latest,))]
    texts = inputs.watched if inputs.watched is not None else DEFAULT_WATCHED
    watched, unresolved = resolve_watched(db, texts, products)
    profiles = [profile.build(db, market.stored_book(db, product_id, latest), product_id, 1,
                              settings, now_ms=now_ms)
                for product_id in products]
    mayor = latest_mayor(db)
    names = dict(db.execute("SELECT item_id, name FROM items").fetchall())
    by_id = {p.product_id: p for p in profiles}
    strategy_plans = plans.run(
        by_id, market.recipes(db), settings,
        mayor_forge_reduction(mayor["perks"]) if mayor else 0.0,
        {**names, **{p.product_id: p.name for p in profiles}}, store.enchant_costs(db))
    return workbook.Report(
        built_ms=now_ms, settings=settings, inputs=inputs, profiles=profiles, watched=watched,
        problems=problems + unresolved, results=results, mayor=mayor, sources=sources(db),
        recipes=recipe_rows(db), names=names, plans=strategy_plans)


def save(book, path):
    """Write the workbook in one step, keeping the previous file as a backup."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.stem}.writing{path.suffix}")
    book.save(temporary)
    try:
        if path.exists():
            shutil.copy2(path, backup_path(path))
        os.replace(temporary, path)
    except PermissionError:
        temporary.unlink(missing_ok=True)
        raise WorkbookLocked(locked_message(path)) from None


def open_file(path):
    if sys.platform == "win32":
        os.startfile(path)  # noqa: the file's default app, normally LibreOffice Calc
    elif sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


def run(db, path=DEFAULT_PATH, offline=False, force=False, now_ms=None, log=print,
        fetch_json=None, fetch_bytes=None, sleep=None):
    """Rebuild the workbook. Returns the collect results; raises WorkbookLocked or RuntimeError."""
    # Looked up at call time, so tests can replace the network.
    fetch_json = fetch_json or http.fetch_json
    fetch_bytes = fetch_bytes or http.fetch_bytes
    sleep = sleep or time.sleep
    started = time.monotonic()
    path = Path(path)
    locks = lock_files(path)
    if locks:
        raise WorkbookLocked(locked_message(path, locks[0]))
    inputs = read_inputs(path)
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)

    results = []
    if not offline:
        results = collect.collect(db, force=force, now_ms=now_ms, fetch_json=fetch_json,
                                  fetch_bytes=fetch_bytes, sleep=sleep)
        _print_results(results, log)
    if market.latest_snapshot_ms(db) is None:
        raise RuntimeError("No Bazaar prices are stored yet, so there is nothing to build. "
                           "Check the connection and run update again.")

    if not offline:
        # Watched items are resolved against the fresh prices, then their history fetched.
        latest = market.latest_snapshot_ms(db)
        products = [row[0] for row in db.execute(
            "SELECT product_id FROM book_summary WHERE snapshot_ms = ?", (latest,))]
        texts = inputs.watched if inputs.watched is not None else DEFAULT_WATCHED
        watched, _ = resolve_watched(db, texts, products)
        ids = [product for _, product in watched if product]
        history = collect.collect(db, skytrack_items=ids, force=force, now_ms=now_ms,
                                  fetch_json=fetch_json, sleep=sleep, core=False)
        _print_results(history, log, quiet=True)
        results += history

    report = build_report(db, inputs, results, now_ms)
    save(workbook.build(report), path)
    log(f"Workbook: {path} ({len(report.profiles):,} products, "
        f"{sum(1 for _, product in report.watched if product)} watched) "
        f"in {time.monotonic() - started:.1f} s")
    for problem in report.problems:
        log(f"Warning: {problem}")
    return results


def _print_results(results, log, quiet=False):
    """One line per step. With quiet, successful Skytrack steps are summarised in one line."""
    if not results:
        return
    shown = [result for result in results if not (quiet and result.ok)]
    if quiet:
        ok = len(results) - len(shown)
        if ok:
            log(f"Skytrack: {ok} watched item(s) up to date or fetched")
    if shown:
        width = max(len(result.source) for result in shown)
        for result in shown:
            log(f"{result.source:<{width}}  {'' if result.ok else 'FAILED: '}{result.message}")
