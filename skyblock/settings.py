"""Assumptions the calculations use, and how they appear on the workbook's Settings tab.

The Settings tab belongs to the user. `update` reads it back before each rebuild,
checks every value, and writes it back as it was. A value that doesn't check out
is kept on the tab as typed, and the default is used until it is fixed.
"""

import dataclasses
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # Bazaar limits (Hypixel SkyBlock wiki, December 2026, with the free Bazaar Flipper level)
    tax_rate: float = 0.01125
    order_slots: int = 21
    sell_offer_cap_coins: float = 1_000_000_000
    max_units_per_buy_order: int = 71_680

    # Forge: HotM Quick Forge. The mayor's reduction is read from the election data.
    quick_forge: float = 0.30

    # Inventory handling
    stack_size: int = 64                 # unstackable items count as 1
    free_inventory_slots: int = 27
    claims_go_to_sacks: bool = False
    minutes_per_inventory_trip: float = 1.0

    # Reading the order book: listings that this many minutes of instant trades
    # would use up don't set the realistic price.
    thin_top_minutes: float = 10.0

    # History
    spike_sigmas: float = 2.0            # flag moves this many daily volatilities from the 7-day level
    spike_min_move: float = 0.03         # ...and at least this large, so calm items aren't flagged for noise
    wide_spread: float = 0.5             # a flip return above this in a busy market is highlighted
    volatility_days: int = 30

    # Strategies
    forge_slots: int = 7
    forge_idle_minutes: float = 5.0      # a finished slot waits this long before you restart it
    min_return: float = 0.01             # smallest return for active flips and crafts
    active_max_hours: float = 1.0        # best-case hours to buy and sell one unit
    patient_min_profit: float = 1_000_000
    list_rows: int = 50                  # rows per list on the Flip and Make tabs
    today_rows: int = 5                  # rows per list on Today


@dataclass(frozen=True)
class Field:
    key: str          # the Settings attribute, also written in the tab's Key column
    label: str
    kind: str         # fraction, int, number or bool
    help: str
    minimum: float = 0
    maximum: float | None = None


SECTIONS = [
    ("Bazaar limits", [
        Field("tax_rate", "Bazaar tax", "fraction",
              "Taken from what you receive when a sell offer fills or you sell instantly. "
              "1.125% at the free Bazaar Flipper maximum.", maximum=0.5),
        Field("order_slots", "Order slots", "int",
              "Buy orders and sell offers you can have open at once.", minimum=1),
        Field("sell_offer_cap_coins", "Sell-offer limit (coins)", "number",
              "Most coins' worth of items you can have listed in sell offers at once.", minimum=1),
        Field("max_units_per_buy_order", "Units per buy order", "int",
              "Most units one buy order can ask for.", minimum=1),
    ]),
    ("Forge", [
        Field("quick_forge", "Quick Forge reduction", "fraction",
              "From the Heart of the Mountain. The mayor's reduction comes from the game "
              "and multiplies with this one.", maximum=0.99),
    ]),
    ("Inventory", [
        Field("stack_size", "Stack size", "int",
              "Units per inventory slot. Items that don't stack count as 1.", minimum=1),
        Field("free_inventory_slots", "Free inventory slots", "int",
              "Slots you keep empty for claiming orders.", minimum=1),
        Field("claims_go_to_sacks", "Claims go to sacks", "bool",
              "TRUE if claimed items go straight into your sacks, so no inventory trips are "
              "counted."),
        Field("minutes_per_inventory_trip", "Minutes per inventory trip", "number",
              "Time to empty a full inventory and come back."),
    ]),
    ("Reading the market", [
        Field("thin_top_minutes", "Thin-top window (minutes)", "number",
              "A price counts as real only if it would survive this many minutes of instant "
              "trades. Smaller listings in front of it are flagged as a thin top."),
        Field("spike_sigmas", "Spike size (usual daily moves)", "number",
              "Flag a price that is this many usual daily moves away from its 7-day level..."),
        Field("spike_min_move", "Smallest spike", "fraction",
              "...and at least this far away, so very calm items aren't flagged for noise.",
              maximum=10),
        Field("wide_spread", "Wide spread", "fraction",
              "Highlight a busy market (10 or more trades an hour on both sides) whose flip "
              "return is above this. Such gaps come from sudden moves or impatient traders, "
              "and can be worth acting on quickly.", maximum=100),
        Field("volatility_days", "History window (days)", "int",
              "Days of history used for the usual daily move and shown on the History tab.",
              minimum=3, maximum=365),
    ]),
    ("Strategies", [
        Field("forge_slots", "Forge slots", "int",
              "Forge slots you use. A Forge batch is one job per slot.", minimum=1, maximum=7),
        Field("forge_idle_minutes", "Forge minutes per job", "number",
              "Minutes a finished slot waits before you claim and restart it. Added to every "
              "job, so very short recipes don't look endlessly fast."),
        Field("min_return", "Smallest return", "fraction",
              "Active flips and crafts below this return after tax are left out. A thin margin "
              "disappears in the first overbid war.", maximum=10),
        Field("active_max_hours", "Active flip round trip (hours)", "number",
              "Active flips are left out when buying and then selling one unit takes longer "
              "than this at best. Slower items belong with patient flips."),
        Field("patient_min_profit", "Patient flip minimum (coins)", "number",
              "Profit per unit a patient flip must make at a conservative exit price."),
        Field("list_rows", "Rows per list", "int",
              "Rows in each list on the Flip and Make tabs.", minimum=1, maximum=1000),
        Field("today_rows", "Rows on Today", "int",
              "Rows from each list shown on Today.", minimum=0, maximum=50),
    ]),
]

FIELDS = {field.key: field for _, fields in SECTIONS for field in fields}

# Items that get 5-minute history from Skytrack: the five main gems, plus Ruby as a reference.
DEFAULT_WATCHED = [f"{tier}_{gem}_GEM" for gem in ("JADE", "SAPPHIRE", "AMBER", "AMETHYST",
                                                   "TOPAZ", "RUBY")
                   for tier in ("FLAWLESS", "PERFECT")]

TRUE_WORDS = {"true", "yes", "y", "1", "on", "sant", "ja"}
FALSE_WORDS = {"false", "no", "n", "0", "off", "falskt", "nej"}

assert set(FIELDS) == {field.name for field in dataclasses.fields(Settings)}


def coerce(field, value):
    """The typed value for a field, or ValueError with a plain-language reason."""
    if field.kind == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        word = str(value).strip().lower()
        if word in TRUE_WORDS:
            return True
        if word in FALSE_WORDS:
            return False
        raise ValueError("should be TRUE or FALSE")

    if isinstance(value, bool):
        raise ValueError("should be a number")
    if isinstance(value, str):
        text = value.strip().replace(" ", "").replace(" ", "")
        percent = text.endswith("%")
        try:
            number = float(text.rstrip("%").replace(",", "."))
        except ValueError:
            raise ValueError("should be a number") from None
        if percent:
            number /= 100
    elif isinstance(value, (int, float)):
        number = float(value)
    else:
        raise ValueError("should be a number")

    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError("should be a number")
    if field.kind == "int":
        if number != int(number):
            raise ValueError("should be a whole number")
        number = int(number)
    if number < field.minimum:
        raise ValueError(f"should be at least {display(field, field.minimum)}")
    if field.maximum is not None and number > field.maximum:
        raise ValueError(f"should be at most {display(field, field.maximum)}")
    return number


def parse(raw):
    """Settings from {key: value as read from the tab}.

    Returns (settings, problems). Missing or blank values use the default
    without a problem; values that don't check out use the default with one.
    """
    values, problems = {}, []
    for key, field in FIELDS.items():
        value = raw.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        try:
            values[key] = coerce(field, value)
        except ValueError as error:
            default = getattr(Settings(), key)
            problems.append(f"Settings: {field.label} is '{value}', which {error}. "
                            f"Using {display(field, default)} until it is fixed.")
    return dataclasses.replace(Settings(), **values), problems


def display(field, value):
    if field.kind == "fraction":
        return f"{value * 100:g}%"
    if field.kind == "bool":
        return "TRUE" if value else "FALSE"
    return f"{value:,g}"
