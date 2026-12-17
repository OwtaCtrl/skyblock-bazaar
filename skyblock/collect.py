"""Fetch each data source and store what changed.

Every source runs on its own, so one failing source doesn't stop the others.
The Bazaar and the mayor are fetched on every run. Items, recipes and Skytrack
history change slowly, so they are refetched only when older than
REFRESH_MS. A once-a-day run therefore refreshes everything.
"""

import sqlite3
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone

from . import http, hypixel, neu, skytrack, store

REFRESH_MS = 20 * 3600 * 1000
SKYTRACK_PAUSE_S = 0.5  # be gentle with a free community service
STEP_ERRORS = (OSError, ValueError, KeyError, TypeError, sqlite3.Error, zipfile.BadZipFile)


@dataclass
class Result:
    source: str
    ok: bool
    message: str


def utc(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def age(ms):
    minutes = max(0, ms) // 60_000
    return f"{minutes} min" if minutes < 120 else f"{minutes // 60} h"


def _fresh(db, source, now_ms, key=""):
    state = store.source_state(db, source, key)
    return state is not None and now_ms - state["fetched_ms"] < REFRESH_MS, state


def bazaar_step(db, now_ms, fetch_json, **_):
    snapshot = hypixel.parse_bazaar(fetch_json(hypixel.BAZAAR_URL))
    saved = store.save_snapshot(db, snapshot, now_ms)
    store.prune_depth(db)
    when = utc(snapshot.snapshot_ms)
    if not saved:
        return f"Snapshot from {when} is already stored"
    message = f"Saved snapshot from {when}: {len(snapshot.summaries):,} products"
    if snapshot.skipped:
        message += f", {len(snapshot.skipped)} skipped as invalid ({', '.join(snapshot.skipped[:5])})"
    return message


def election_step(db, now_ms, fetch_json, **_):
    election = hypixel.parse_election(fetch_json(hypixel.ELECTION_URL))
    store.save_mayor(db, now_ms, election)
    message = election["mayor"]
    if election["minister"]:
        message += f", minister {election['minister']}"
    if election["current_election"]:
        message += " (an election is in progress)"
    return message


def items_step(db, now_ms, fetch_json, force, **_):
    fresh, state = _fresh(db, "items", now_ms)
    if fresh and not force:
        return f"Up to date (fetched {age(now_ms - state['fetched_ms'])} ago)"
    last_updated, items = hypixel.parse_items(fetch_json(hypixel.ITEMS_URL))
    store.replace_items(db, items)
    store.set_source_state(db, "items", now_ms, version=str(last_updated))
    priced = sum(item["npc_sell_price"] is not None for item in items)
    return f"{len(items):,} items, {priced:,} with an NPC sell price"


def recipes_step(db, now_ms, fetch_bytes, force, **_):
    fresh, state = _fresh(db, "neu", now_ms)
    if fresh and not force:
        return f"Up to date (checked {age(now_ms - state['fetched_ms'])} ago)"
    sha = neu.latest_commit(fetch_bytes)
    have_recipes = (db.execute("SELECT 1 FROM recipes LIMIT 1").fetchone()
                    and db.execute("SELECT 1 FROM enchant_costs LIMIT 1").fetchone())
    if state and state["version"] == sha and have_recipes and not force:
        store.set_source_state(db, "neu", now_ms, version=sha)
        return f"Unchanged at NEU commit {sha[:7]}"
    # The repository is about 23 MB, so it is downloaded only when it changed.
    archive = fetch_bytes(neu.ZIP_URL.format(sha=sha))
    recipes, unreadable = neu.parse_repo_zip(archive)
    if not recipes:
        raise ValueError("the NEU repository contained no recipes")
    store.replace_recipes(db, recipes)
    store.replace_enchant_costs(db, neu.parse_enchant_costs(archive))
    store.set_source_state(db, "neu", now_ms, version=sha)
    forge = sum(recipe["kind"] == "forge" for recipe in recipes)
    message = (f"{forge:,} Forge and {len(recipes) - forge:,} crafting recipes "
               f"from NEU commit {sha[:7]}")
    if unreadable:
        message += f" ({unreadable} item files unreadable)"
    return message


def skytrack_step(db, now_ms, fetch_json, force, product_id, **_):
    fresh, state = _fresh(db, "skytrack", now_ms, key=product_id)
    if fresh and not force:
        return f"Up to date (fetched {age(now_ms - state['fetched_ms'])} ago)"
    try:
        payload = fetch_json(skytrack.url(product_id))
    except http.NotFound:
        raise ValueError("Skytrack doesn't track this item") from None
    samples = skytrack.parse_samples(payload)
    added = store.save_samples(db, product_id, "skytrack", samples)
    store.set_source_state(db, "skytrack", now_ms, key=product_id)
    if not samples:
        return "No quotes returned"
    return (f"{added:,} new of {len(samples):,} quotes, "
            f"{utc(samples[0][0])[:10]} to {utc(samples[-1][0])[:10]}")


def collect(db, skytrack_items=(), force=False, now_ms=None,
            fetch_json=http.fetch_json, fetch_bytes=http.fetch_bytes, sleep=time.sleep,
            core=True):
    """Run each step and return one Result per step, in order.

    core=False skips the Bazaar, mayor, items and recipes and fetches only
    the Skytrack history.
    """
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    context = {"now_ms": now_ms, "fetch_json": fetch_json, "fetch_bytes": fetch_bytes,
               "force": force}
    steps = [("Bazaar", bazaar_step, {}), ("Mayor", election_step, {}),
             ("Items", items_step, {}), ("Recipes", recipes_step, {})] if core else []
    for product_id in dict.fromkeys(item.strip().upper() for item in skytrack_items):
        steps.append((f"Skytrack {product_id}", skytrack_step, {"product_id": product_id}))

    results = []
    for index, (source, step, extra) in enumerate(steps):
        if step is skytrack_step and index > 0 and steps[index - 1][1] is skytrack_step:
            sleep(SKYTRACK_PAUSE_S)
        try:
            results.append(Result(source, True, step(db, **context, **extra)))
        except STEP_ERRORS as error:
            results.append(Result(source, False, str(error) or type(error).__name__))
    return results
