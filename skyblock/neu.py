"""Recipes from the NotEnoughUpdates repository.

The repository holds one JSON file per item under `items/`. Recipes appear in
two formats:

- `recipes`: a list of typed recipes. `forge` lists `inputs` and a `duration`
  in seconds. `crafting` uses grid cells A1..C3.
- `recipe`: an older top-level crafting grid with an optional output `count`.

Entries are written "ITEM_ID:count". NEU writes damage values with a dash
(INK_SACK-3) where Hypixel uses a colon (INK_SACK:3). Recipes are stored with
Hypixel's IDs, so they join directly with Bazaar data.
"""

import io
import json
import os
import re
import zipfile

REPO = "NotEnoughUpdates/NotEnoughUpdates-REPO"
COMMIT_URL = f"https://api.github.com/repos/{REPO}/commits/master"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/{{sha}}"
COMMIT_HEADERS = {"Accept": "application/vnd.github.sha"}

GRID = [f"{row}{column}" for row in "ABC" for column in "123"]
ITEM_FILE = re.compile(r"^[^/]+/items/[^/]+\.json$")
SHA = re.compile(r"^[0-9a-f]{40}$")
DAMAGE_VALUE = re.compile(r"-(\d+)$")


def commit_headers(environ=os.environ):
    """Headers for the commit lookup. In a GitHub job, the job's token avoids the low
    limit GitHub puts on unauthenticated requests from its shared machines."""
    token = environ.get("GITHUB_TOKEN")
    return {**COMMIT_HEADERS, **({"Authorization": f"Bearer {token}"} if token else {})}


def latest_commit(fetch_bytes):
    sha = fetch_bytes(COMMIT_URL, headers=commit_headers()).decode("ascii").strip()
    if not SHA.match(sha):
        raise ValueError(f"unexpected commit id from GitHub: {sha[:60]!r}")
    return sha


def to_hypixel_id(neu_id):
    return DAMAGE_VALUE.sub(r":\1", neu_id)


def parse_entry(entry):
    """'INK_SACK-3:32' -> ('INK_SACK:3', 32). A missing count means one."""
    item_id, separator, count = entry.rpartition(":")
    if not separator:
        return to_hypixel_id(entry), 1
    number = float(count)
    if number <= 0:
        raise ValueError(f"invalid count in {entry!r}")
    return to_hypixel_id(item_id), int(number) if number.is_integer() else number


def _inputs(entries):
    totals = {}
    for entry in entries:
        if entry:
            item_id, count = parse_entry(entry)
            totals[item_id] = totals.get(item_id, 0) + count
    return totals


def _output_count(value):
    count = int(value or 1)
    if count < 1:
        raise ValueError(f"invalid output count {value!r}")
    return count


def item_recipes(item):
    """Forge and crafting recipes for one NEU item file."""
    output = item["internalname"]
    requirement = (item.get("crafttext") or "").strip() or None
    recipes = []
    for recipe in item.get("recipes") or []:
        kind = recipe.get("type")
        if kind == "forge":
            inputs = _inputs(recipe.get("inputs", []))
            duration = int(recipe["duration"])
        elif kind == "crafting":
            inputs = _inputs(recipe.get(cell) for cell in GRID)
            duration = None
        else:
            continue  # npc_shop, trade, drops and katgrade are out of scope
        recipes.append({
            "output_id": to_hypixel_id(recipe.get("overrideOutputId") or output),
            "kind": kind,
            "output_count": _output_count(recipe.get("count")),
            "duration_s": duration,
            "requirement": requirement,
            "inputs": inputs,
        })
    grid = item.get("recipe")
    if isinstance(grid, dict) and any(grid.get(cell) for cell in GRID):
        recipes.append({
            "output_id": to_hypixel_id(output),
            "kind": "crafting",
            "output_count": _output_count(grid.get("count")),
            "duration_s": None,
            "requirement": requirement,
            "inputs": _inputs(grid.get(cell) for cell in GRID),
        })
    # A few items carry the same recipe in both formats.
    unique = []
    for recipe in recipes:
        if recipe not in unique:
            unique.append(recipe)
    return [recipe for recipe in unique if recipe["inputs"]]


ENCHANTS_FILE = re.compile(r"^[^/]+/constants/enchants\.json$")


def parse_enchant_costs(data):
    """{enchantment ID: [anvil XP cost per level]} from constants/enchants.json in the zip.

    Missing or unreadable, it returns {}: the costs only refine the book-combining list.
    """
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        name = next((name for name in archive.namelist() if ENCHANTS_FILE.match(name)), None)
        if name is None:
            return {}
        try:
            costs = json.loads(archive.read(name))["enchants_xp_cost"]
        except (KeyError, TypeError, ValueError):
            return {}
    return {enchantment.upper(): [float(cost) for cost in levels]
            for enchantment, levels in costs.items()
            if isinstance(levels, list) and all(isinstance(cost, (int, float)) for cost in levels)}


def parse_repo_zip(data):
    """Return (recipes, unreadable file count) from a zip of the repository."""
    recipes, unreadable = [], 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if not ITEM_FILE.match(name):
                continue
            try:
                recipes.extend(item_recipes(json.loads(archive.read(name))))
            except (KeyError, TypeError, ValueError):
                unreadable += 1
    return recipes, unreadable
