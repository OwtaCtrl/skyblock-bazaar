"""SQLite storage for market data, items, recipes and game context.

Bazaar terms follow skyblock.hypixel: ask = lowest sell offer, bid = highest
buy order. Times are Unix milliseconds in UTC.

Retention: the per-product summary of every snapshot is kept permanently.
Full order-book depth is kept for 14 days. It is about 40 times larger than
the summaries, and pricing a trade needs only the latest book; the extra days
are kept in case later features want them.
"""

import json
import sqlite3
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "skyblock.sqlite3"
SCHEMA_VERSION = 1
DEPTH_RETENTION_MS = 14 * 24 * 3600 * 1000

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    snapshot_ms INTEGER PRIMARY KEY,      -- Hypixel's lastUpdated
    fetched_ms INTEGER NOT NULL,
    products INTEGER NOT NULL,
    skipped INTEGER NOT NULL
);

-- One row per product per snapshot. *_top: at the best price. *_1pct and
-- *_5pct: within that distance of the best price, among the visible levels
-- (Hypixel shows up to 30 per side). *_total: the whole side.
CREATE TABLE IF NOT EXISTS book_summary (
    snapshot_ms INTEGER NOT NULL REFERENCES snapshots,
    product_id TEXT NOT NULL,
    ask REAL, ask_units_top INTEGER NOT NULL, ask_orders_top INTEGER NOT NULL,
    ask_units_1pct INTEGER NOT NULL, ask_orders_1pct INTEGER NOT NULL,
    ask_units_5pct INTEGER NOT NULL, ask_levels INTEGER NOT NULL,
    bid REAL, bid_units_top INTEGER NOT NULL, bid_orders_top INTEGER NOT NULL,
    bid_units_1pct INTEGER NOT NULL, bid_orders_1pct INTEGER NOT NULL,
    bid_units_5pct INTEGER NOT NULL, bid_levels INTEGER NOT NULL,
    ask_units_total INTEGER NOT NULL, ask_orders_total INTEGER NOT NULL,
    bid_units_total INTEGER NOT NULL, bid_orders_total INTEGER NOT NULL,
    instant_buys_7d INTEGER NOT NULL,     -- rolling 7 days; never sum across snapshots
    instant_sells_7d INTEGER NOT NULL,
    PRIMARY KEY (snapshot_ms, product_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS book_levels (
    snapshot_ms INTEGER NOT NULL REFERENCES snapshots,
    product_id TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('ask', 'bid')),
    level INTEGER NOT NULL,               -- 1 = best price
    price REAL NOT NULL,
    units INTEGER NOT NULL,
    orders INTEGER NOT NULL,
    PRIMARY KEY (snapshot_ms, product_id, side, level)
) WITHOUT ROWID;

-- Price history from every source in one shape, for baselines and volatility.
CREATE TABLE IF NOT EXISTS price_samples (
    product_id TEXT NOT NULL,
    source TEXT NOT NULL,                 -- 'hypixel' or 'skytrack'
    sample_ms INTEGER NOT NULL,
    ask REAL,
    bid REAL,
    PRIMARY KEY (product_id, source, sample_ms)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS items (
    item_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    tier TEXT,
    category TEXT,
    npc_sell_price REAL,                  -- NULL when the item has none
    unstackable INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS recipes (
    recipe_id INTEGER PRIMARY KEY,
    output_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('forge', 'crafting')),
    output_count INTEGER NOT NULL,
    duration_s INTEGER,                   -- Forge base time, before any reduction
    requirement TEXT
);
CREATE INDEX IF NOT EXISTS recipes_by_output ON recipes (output_id);

CREATE TABLE IF NOT EXISTS recipe_inputs (
    recipe_id INTEGER NOT NULL REFERENCES recipes ON DELETE CASCADE,
    input_id TEXT NOT NULL,               -- SKYBLOCK_COIN for coin costs
    count REAL NOT NULL,
    PRIMARY KEY (recipe_id, input_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS mayors (
    observed_ms INTEGER PRIMARY KEY,
    year INTEGER,
    mayor TEXT NOT NULL,
    minister TEXT,
    perks TEXT NOT NULL,                  -- JSON list of {holder, name, description}
    current_election TEXT                 -- JSON, NULL outside elections
);

-- Anvil experience cost per enchantment level, from NEU. A level whose cost jumps
-- usually drops rather than being made by combining two books.
CREATE TABLE IF NOT EXISTS enchant_costs (
    enchantment TEXT NOT NULL,            -- as in Bazaar IDs: ENCHANTMENT_<this>_<level>
    level INTEGER NOT NULL,
    xp REAL NOT NULL,
    PRIMARY KEY (enchantment, level)
) WITHOUT ROWID;

-- When each source was last fetched, and which version it returned.
CREATE TABLE IF NOT EXISTS source_state (
    source TEXT NOT NULL,
    key TEXT NOT NULL DEFAULT '',
    version TEXT,
    fetched_ms INTEGER NOT NULL,
    PRIMARY KEY (source, key)
) WITHOUT ROWID;
"""

SUMMARY_COLUMNS = [
    "snapshot_ms", "product_id",
    "ask", "ask_units_top", "ask_orders_top", "ask_units_1pct", "ask_orders_1pct",
    "ask_units_5pct", "ask_levels",
    "bid", "bid_units_top", "bid_orders_top", "bid_units_1pct", "bid_orders_1pct",
    "bid_units_5pct", "bid_levels",
    "ask_units_total", "ask_orders_total", "bid_units_total", "bid_orders_total",
    "instant_buys_7d", "instant_sells_7d",
]


def connect(path=DEFAULT_PATH):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        db.close()
        raise RuntimeError(f"{path} was written by a newer version of this tool")
    db.executescript(SCHEMA)
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return db


def save_snapshot(db, snapshot, fetched_ms):
    """Store a Bazaar snapshot. Returns False if it is already stored."""
    with db:
        if db.execute("SELECT 1 FROM snapshots WHERE snapshot_ms = ?",
                      (snapshot.snapshot_ms,)).fetchone():
            return False
        db.execute("INSERT INTO snapshots VALUES (?, ?, ?, ?)",
                   (snapshot.snapshot_ms, fetched_ms, len(snapshot.summaries),
                    len(snapshot.skipped)))
        placeholders = ", ".join(f":{column}" for column in SUMMARY_COLUMNS)
        db.executemany(
            f"INSERT INTO book_summary ({', '.join(SUMMARY_COLUMNS)}) VALUES ({placeholders})",
            ({"snapshot_ms": snapshot.snapshot_ms, **summary} for summary in snapshot.summaries))
        db.executemany("INSERT INTO book_levels VALUES (?, ?, ?, ?, ?, ?, ?)",
                       ((snapshot.snapshot_ms, *level) for level in snapshot.levels))
        db.executemany("INSERT OR IGNORE INTO price_samples VALUES (?, 'hypixel', ?, ?, ?)",
                       snapshot.samples)
    return True


def prune_depth(db, retention_ms=DEPTH_RETENTION_MS):
    """Drop order-book depth older than the retention window. Summaries stay."""
    with db:
        cursor = db.execute(
            """DELETE FROM book_levels
               WHERE snapshot_ms < (SELECT MAX(snapshot_ms) FROM snapshots) - ?""",
            (retention_ms,))
    return cursor.rowcount


def save_samples(db, product_id, source, samples):
    """Add (sample_ms, ask, bid) rows. Returns how many were new."""
    with db:
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO price_samples VALUES (?, ?, ?, ?, ?)",
                       ((product_id, source, *sample) for sample in samples))
        return db.total_changes - before


def replace_items(db, items):
    with db:
        db.execute("DELETE FROM items")
        db.executemany(
            """INSERT INTO items VALUES
               (:item_id, :name, :tier, :category, :npc_sell_price, :unstackable)""", items)


def replace_recipes(db, recipes):
    with db:
        db.execute("DELETE FROM recipes")  # inputs go with them (ON DELETE CASCADE)
        for recipe in recipes:
            recipe_id = db.execute(
                """INSERT INTO recipes (output_id, kind, output_count, duration_s, requirement)
                   VALUES (:output_id, :kind, :output_count, :duration_s, :requirement)""",
                recipe).lastrowid
            db.executemany("INSERT INTO recipe_inputs VALUES (?, ?, ?)",
                           ((recipe_id, item_id, count)
                            for item_id, count in recipe["inputs"].items()))


def replace_enchant_costs(db, costs):
    with db:
        db.execute("DELETE FROM enchant_costs")
        db.executemany("INSERT INTO enchant_costs VALUES (?, ?, ?)",
                       ((enchantment, level, xp) for enchantment, levels in costs.items()
                        for level, xp in enumerate(levels, start=1)))


def enchant_costs(db):
    costs = {}
    for enchantment, level, xp in db.execute(
            "SELECT enchantment, level, xp FROM enchant_costs ORDER BY enchantment, level"):
        costs.setdefault(enchantment, {})[level] = xp
    return costs


def save_mayor(db, observed_ms, election):
    with db:
        db.execute(
            "INSERT OR REPLACE INTO mayors VALUES (?, ?, ?, ?, ?, ?)",
            (observed_ms, election["year"], election["mayor"], election["minister"],
             json.dumps(election["perks"], ensure_ascii=False),
             json.dumps(election["current_election"], ensure_ascii=False)
             if election["current_election"] else None))


def source_state(db, source, key=""):
    return db.execute("SELECT version, fetched_ms FROM source_state WHERE source = ? AND key = ?",
                      (source, key)).fetchone()


def set_source_state(db, source, fetched_ms, version=None, key=""):
    with db:
        db.execute("INSERT OR REPLACE INTO source_state VALUES (?, ?, ?, ?)",
                   (source, key, version, fetched_ms))
