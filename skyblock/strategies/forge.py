"""Forge: every NEU Forge recipe, ranked by coins per Forge-slot hour.

Prices: inputs are bought with buy orders at the #1 spot, and the output is
sold with a sell offer at the #1 spot, after tax. Crystals count as free, since
you always have them, and coin costs count at face value.

Material routes: an input can be bought as it is, or crafted from a lower tier
through single-input crafting recipes (Rough -> Flawed -> Fine -> Flawless
gemstones, Enchanted Diamond -> Enchanted Diamond Block). Each input uses the
cheapest route whose buy orders fit your order slots. Every route is listed
with its handling, so you can judge whether the saving is worth the clicks.
"""

import dataclasses
from dataclasses import dataclass

from ..fmt import coins, duration
from ..rules import buy_orders_needed, forge_hours, inventory_trips
from . import Row, buy_order_price, ranked, sell_offer_price, warnings as market_warnings

COINS = "SKYBLOCK_COIN"
ROUTE_DEPTH = 3   # Flawless <- Fine <- Flawed <- Rough


def is_free(item_id):
    """Crystals are always on hand (settled with the user), so they cost nothing."""
    return item_id.endswith("_CRYSTAL")


@dataclass(frozen=True)
class Route:
    """How to get one unit of `target`: buy `tier` and craft it up the chain."""
    target: str
    chain: tuple        # ((item, units per unit of target), ...) from the bought tier up to target
    price: float        # buy-order price of the bought tier

    @property
    def tier(self):
        return self.chain[0][0]

    @property
    def per_unit(self):
        return self.chain[0][1]

    @property
    def cost_per_unit(self):
        return self.per_unit * self.price

    @property
    def crafted(self):
        return len(self.chain) > 1


@dataclass(frozen=True)
class RouteUse:
    """A route at the size of one Forge batch."""
    recipe_output: str
    route: Route
    units_per_job: float    # units of the target per job
    jobs: int
    buy_orders: int
    trips: int
    minutes: float
    buy_hours: float | None
    chosen: bool = False
    fits: bool = True

    @property
    def units_bought(self):
        return self.route.per_unit * self.units_per_job * self.jobs

    @property
    def cost_per_job(self):
        return self.route.cost_per_unit * self.units_per_job


def single_input_crafts(recipes):
    """{output: [(input, units of input per unit of output)]} for compaction-style crafts.

    Inputs needn't be on the Bazaar: a tier that isn't traded can still be crafted
    from one below it that is.
    """
    crafts = {}
    for recipe in recipes:
        if recipe.kind != "crafting" or len(recipe.inputs) != 1:
            continue
        (input_id, count), = recipe.inputs.items()
        if recipe.output_count:
            crafts.setdefault(recipe.output_id, []).append((input_id, count / recipe.output_count))
    return crafts


def routes(target, profiles, crafts, depth=ROUTE_DEPTH, seen=()):
    """Every way to get `target` from the Bazaar, buying it or crafting it up from lower tiers."""
    found = []
    price = buy_order_price(profiles.get(target))
    if price:
        found.append(Route(target, ((target, 1.0),), price))
    if depth == 0:
        return found
    for input_id, per_unit in crafts.get(target, []):
        if input_id in seen or input_id == target:
            continue
        for lower in routes(input_id, profiles, crafts, depth - 1, seen + (target,)):
            chain = tuple((item, units * per_unit) for item, units in lower.chain) + ((target, 1.0),)
            found.append(Route(target, chain, lower.price))
    return found


def use(route, recipe_output, units_per_job, profiles, settings):
    jobs = settings.forge_slots
    bought = route.per_unit * units_per_job * jobs
    trips = 0
    if not settings.claims_go_to_sacks:
        # Every tier passes through the inventory once: claimed, then crafted up.
        trips = sum(inventory_trips(units * units_per_job * jobs, settings.stack_size,
                                    settings.free_inventory_slots)
                    for _, units in route.chain)
    sells = profiles[route.tier].instant_sells_per_hour
    return RouteUse(recipe_output, route, units_per_job, jobs,
                    buy_orders_needed(bought, settings.max_units_per_buy_order), trips,
                    trips * settings.minutes_per_inventory_trip,
                    bought / sells if sells else None)


def choose(uses, settings):
    """The cheapest route whose buy orders fit in your order slots, or the cheapest of all."""
    fitting = [u for u in uses if u.buy_orders <= settings.order_slots]
    pool = fitting or uses
    best = min(pool, key=lambda u: (u.cost_per_job, u.trips, len(u.route.chain)))
    return [dataclasses.replace(u, chosen=u is best, fits=u.buy_orders <= settings.order_slots)
            for u in uses]


def evaluate(recipe, profiles, crafts, settings, mayor_reduction, names):
    """(row, route uses) for one recipe. The row has rank None when it can't be priced."""
    name = names.get(recipe.output_id, recipe.output_id)
    hours = forge_hours(recipe.duration_s or 0, settings.quick_forge, mayor_reduction)
    slot_hours = hours + settings.forge_idle_minutes / 60
    output = profiles.get(recipe.output_id)

    def unpriced(reason):
        return Row(f"Forge {name}", recipe.output_id, None, None, None, None, None, None, None,
                   reason=reason, details={"Forge hours": hours, "Requirement": recipe.requirement,
                                           "Inputs": _inputs_text(recipe, names)}), []

    if output is None:
        return unpriced("Not priced: the output isn't on the Bazaar (Auction House or untradeable).")
    missing = [item for item in recipe.inputs
               if item != COINS and not is_free(item) and not routes(item, profiles, crafts)]
    if missing:
        listed = ", ".join(names.get(item, item) for item in missing)
        return unpriced(f"Not priced: {listed} can't be bought on the Bazaar.")

    sell = sell_offer_price(output)
    warnings = market_warnings(output)
    if sell:
        value = sell * (1 - settings.tax_rate) * recipe.output_count
    elif output.bid:
        value = output.bid * (1 - settings.tax_rate) * recipe.output_count
        warnings.append("No sell offers to undercut, so the output is valued at the highest "
                        "buy order.")
    else:
        return unpriced("Not priced: nobody is buying or selling the output right now.")

    cost, chosen, all_uses, bought = 0.0, [], [], []
    flagged = bool(output.flags)
    for item, count in sorted(recipe.inputs.items()):
        if item == COINS:
            cost += count
            continue
        if is_free(item):
            continue
        uses = choose([use(route, recipe.output_id, count, profiles, settings)
                       for route in routes(item, profiles, crafts)], settings)
        best = next(u for u in uses if u.chosen)
        cost += best.cost_per_job
        chosen.append(best)
        all_uses += uses
        if not best.fits:
            warnings.append(f"{names.get(item, item)} needs {best.buy_orders:,} buy orders for "
                            f"{settings.forge_slots} jobs, more than your "
                            f"{settings.order_slots} order slots.")
        tier = profiles[best.route.tier]
        if any(flag.startswith("Price spike") for flag in tier.flags):
            flagged = True
            warnings.append(f"Input {names.get(best.route.tier, best.route.tier)} is in a "
                            f"price spike.")
        bought.append(best)

    profit = value - cost
    buy_hours = [u.buy_hours for u in chosen]
    material_hours = None if any(h is None for h in buy_hours) else max(buy_hours, default=0.0)
    sells_per_hour = output.instant_buys_per_hour
    absorbed_per_day = sells_per_hour * 24 / recipe.output_count
    made_per_day = settings.forge_slots * 24 / slot_hours
    if made_per_day > absorbed_per_day:
        warnings.append(f"Your {settings.forge_slots} slots can make {made_per_day:,.0f} a day, "
                        f"but instant buyers take about {absorbed_per_day:,.1f} a day.")

    routes_text = "; ".join(
        f"{_amount(u.route.per_unit * u.units_per_job)} {names.get(u.route.tier, u.route.tier)}"
        + (" crafted up" if u.route.crafted else "") for u in chosen) or "only coins"
    row = Row(
        action=f"Forge {name}",
        product_id=recipe.output_id,
        rank=profit / slot_hours,
        profit=profit,
        capital=cost,
        hours=material_hours,
        flow=sells_per_hour,
        deviation=output.deviation,
        risk=profit / value if value > 0 else None,
        warnings=warnings,
        flagged=flagged,
        highlight=bool(output.highlights),
        reason=_reason(routes_text, hours, value, sum(u.minutes for u in chosen), settings),
        details={
            "Forge hours": hours,
            "Sell price": sell or output.bid,
            "7-day offer": output.baseline7.ask,
            "Input cost": cost,
            "Sell time for a batch (h)": settings.forge_slots * recipe.output_count / sells_per_hour
            if sells_per_hour else None,
            "Market buys per day": absorbed_per_day,
            "Buy orders for a batch": sum(u.buy_orders for u in chosen),
            "Handling minutes for a batch": sum(u.minutes for u in chosen),
            "Requirement": recipe.requirement,
            "Inputs": _inputs_text(recipe, names),
            "Rival offers": output.book.summary["ask_orders_1pct"],
        })
    return row, all_uses


def _reason(routes_text, hours, value, minutes, settings):
    text = (f"Buy {routes_text}. {duration(hours)} in the Forge. Sells for {coins(value)} "
            f"after tax.")
    if minutes >= 1:
        text += (f" About {minutes:,.0f} minutes of claiming and crafting for "
                 f"{settings.forge_slots} jobs.")
    return text


def _amount(units):
    return f"{units:,.0f}" if units >= 10 or units == int(units) else f"{units:,.2f}"


def _inputs_text(recipe, names):
    return ", ".join(f"{_amount(count)} {names.get(item, item)}"
                     for item, count in sorted(recipe.inputs.items()))


def run(recipes, profiles, settings, mayor_reduction, names):
    """(ranked rows, unpriced rows, route uses for priced recipes)."""
    crafts = single_input_crafts(recipes)
    priced, unpriced, uses = [], [], []
    for recipe in recipes:
        if recipe.kind != "forge":
            continue
        row, recipe_uses = evaluate(recipe, profiles, crafts, settings, mayor_reduction, names)
        if row.rank is None:
            unpriced.append(row)
        else:
            priced.append(row)
            uses += recipe_uses
    # One row per output: NEU can list a recipe twice.
    best = {}
    for row in ranked(priced):
        best.setdefault(row.product_id, row)
    return ranked(best.values()), sorted(unpriced, key=lambda row: row.action), uses
