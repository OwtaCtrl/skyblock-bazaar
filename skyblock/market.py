"""Loading market data for calculations, from the database or a live snapshot."""

import json
from dataclasses import dataclass

SUMMARY_SKIP = {"snapshot_ms"}


@dataclass(frozen=True)
class Book:
    snapshot_ms: int
    summary: dict
    asks: list   # (price, units, orders), lowest first
    bids: list   # highest first


class UnknownProduct(LookupError):
    pass


def latest_snapshot_ms(db):
    return db.execute("SELECT MAX(snapshot_ms) FROM snapshots").fetchone()[0]


def stored_book(db, product_id, snapshot_ms=None):
    """The order book for one product from the newest stored snapshot."""
    snapshot_ms = snapshot_ms or latest_snapshot_ms(db)
    row = db.execute("SELECT * FROM book_summary WHERE snapshot_ms = ? AND product_id = ?",
                     (snapshot_ms, product_id)).fetchone()
    if row is None:
        return None
    sides = {"ask": [], "bid": []}
    for side, price, units, orders in db.execute(
            """SELECT side, price, units, orders FROM book_levels
               WHERE snapshot_ms = ? AND product_id = ? ORDER BY side, level""",
            (snapshot_ms, product_id)):
        sides[side].append((price, units, orders))
    summary = {key: row[key] for key in row.keys() if key not in SUMMARY_SKIP}
    return Book(snapshot_ms, summary, sides["ask"], sides["bid"])


def snapshot_book(snapshot, product_id):
    """The order book for one product from a parsed, unstored snapshot."""
    summary = next((row for row in snapshot.summaries if row["product_id"] == product_id), None)
    if summary is None:
        return None
    sides = {"ask": [], "bid": []}
    for product, side, _, price, units, orders in snapshot.levels:
        if product == product_id:
            sides[side].append((price, units, orders))
    return Book(snapshot.snapshot_ms, summary, sides["ask"], sides["bid"])


def samples(db, product_id, since_ms=0, source=None):
    """(sample_ms, ask, bid) quotes in time order, from one source or all of them."""
    query = """SELECT sample_ms, ask, bid FROM price_samples
               WHERE product_id = ? AND sample_ms >= ?"""
    parameters = [product_id, since_ms]
    if source:
        query += " AND source = ?"
        parameters.append(source)
    rows = db.execute(query + " ORDER BY sample_ms", parameters).fetchall()
    # Two sources can quote the same moment. Keep one quote per millisecond.
    return list({row[0]: tuple(row) for row in rows}.values())


ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]


def fallback_name(product_id):
    """A readable name for products missing from Hypixel's item list, such as books."""
    words = product_id.split("_")
    if words[0] == "ENCHANTMENT" and words[-1].isdigit() and int(words[-1]) < len(ROMAN):
        return " ".join(word.capitalize() for word in words[1:-1]) + " " + ROMAN[int(words[-1])]
    if words[0] == "ESSENCE" and len(words) > 1:
        return " ".join(word.capitalize() for word in words[1:]) + " Essence"
    return " ".join(word.capitalize() for word in product_id.replace(":", " ").split("_"))


def item(db, item_id):
    return db.execute("SELECT * FROM items WHERE item_id = ?", (item_id,)).fetchone()


def forge_seconds(db, output_id):
    """Base Forge time for an item, or None if the Forge doesn't make it."""
    row = db.execute("SELECT MIN(duration_s) FROM recipes WHERE kind = 'forge' AND output_id = ?",
                     (output_id,)).fetchone()
    return row[0]


def mayor_perks(db):
    row = db.execute("SELECT perks FROM mayors ORDER BY observed_ms DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row else []


def resolve(db, text, products):
    """Turn what the user typed into a Bazaar product ID.

    Accepts the product ID in any case, with spaces for underscores, or the
    item's name. A unique partial name also works ("perfect ruby").
    """
    products = set(products)
    candidate = "_".join(text.strip().upper().split())
    if candidate in products:
        return candidate
    wanted = " ".join(text.lower().split())
    names = {row[0]: row[1] for row in db.execute("SELECT item_id, name FROM items")
             if row[0] in products}
    exact = [product for product, name in names.items() if name.lower() == wanted]
    if len(exact) == 1:
        return exact[0]
    # Match IDs as well as names: the item list may not be loaded yet.
    partial = sorted(product for product in products
                     if wanted in names.get(product, "").lower()
                     or wanted.replace(" ", "_") in product.lower())
    if len(partial) == 1:
        return partial[0]
    if partial:
        shown = ", ".join(f"{names.get(product, product)} ({product})" for product in partial[:6])
        more = f" and {len(partial) - 6} more" if len(partial) > 6 else ""
        raise UnknownProduct(f"'{text}' matches several products: {shown}{more}")
    raise UnknownProduct(f"No Bazaar product matches '{text}'")


@dataclass(frozen=True)
class Recipe:
    recipe_id: int
    output_id: str
    kind: str                # forge or crafting
    output_count: int
    duration_s: int | None   # Forge base time
    requirement: str | None
    inputs: dict             # input ID -> count per recipe


def recipes(db, kind=None):
    """Every stored recipe with its inputs, in a stable order."""
    query = "SELECT * FROM recipes" + (" WHERE kind = ?" if kind else "") + " ORDER BY recipe_id"
    found = {row["recipe_id"]: (row, {}) for row in db.execute(query, (kind,) if kind else ())}
    for recipe_id, input_id, count in db.execute(
            "SELECT recipe_id, input_id, count FROM recipe_inputs ORDER BY recipe_id, input_id"):
        if recipe_id in found:
            found[recipe_id][1][input_id] = count
    return [Recipe(row["recipe_id"], row["output_id"], row["kind"], row["output_count"],
                   row["duration_s"], row["requirement"], inputs)
            for row, inputs in found.values()]
