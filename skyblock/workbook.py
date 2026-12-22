"""The workbook: one .xlsx built for LibreOffice Calc, which also opens in Google Sheets and Excel.

Every figure is calculated in Python and written as a value. The only formulas
are lookups on the Item tab (INDEX, MATCH, IFERROR, ROUNDUP, NA), which work
the same in all three apps. No macros.

Tabs: Today, Item, Settings, then the data tabs (Market, History, Recipes) and
About, which explains every data column. The Settings tab and the Item tab's
two yellow cells belong to the user: `update` reads them back first and
writes them back as they were.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from openpyxl import Workbook, load_workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import history, lists
from .hypixel import clean_text
from .fmt import duration
from .rules import forge_hours, mayor_forge_reduction
from .settings import FIELDS, SECTIONS, Settings
from .strategies.plans import Plans

INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
TITLE_FONT = Font(bold=True, size=14)
SECTION_FONT = Font(bold=True, size=12)
HEADER_FONT = Font(bold=True)
NOTE_FONT = Font(italic=True, color="666666")
QUIET_FONT = Font(color="999999", size=9)

COINS = "#,##0.0"
UNITS = "#,##0"
RATE = "#,##0.0"
PERCENT = "0.0%"
SETTING_PERCENT = "0.0##%"
DECIMAL = "0.00"
DATE = "yyyy-mm-dd"

SETTINGS = "Settings"
WATCH_KEY = "watched_items"
KEY_COLUMN = 4             # Settings tab: column D holds each row's key
ITEM_CELL, QUANTITY_CELL = "B3", "B4"
EXCEL_EPOCH = date(1899, 12, 30)
PERFECT_GEM_SECONDS = 20 * 3600
COINS_ID = "SKYBLOCK_COIN"


@dataclass
class Inputs:
    """What the user typed into the workbook, exactly as read."""
    settings: dict = field(default_factory=dict)   # key -> raw value
    watched: list | None = None                    # None: the workbook had no list yet
    item: object = None
    quantity: object = None


@dataclass
class Report:
    """Everything one rebuild writes."""
    built_ms: int
    settings: Settings
    inputs: Inputs
    profiles: list                  # one profile.Profile per Bazaar product
    watched: list                   # (text as typed, product ID or None)
    problems: list                  # warnings for the Today tab
    results: list                   # collect.Result for each step this run
    mayor: dict | None = None
    sources: dict = field(default_factory=dict)    # source -> (fetched_ms, version)
    recipes: list = field(default_factory=list)    # rows from the database
    names: dict = field(default_factory=dict)      # item ID -> name, for recipe inputs
    plans: Plans = field(default_factory=Plans)    # every strategy's rows


@dataclass(frozen=True)
class Column:
    header: str
    value: object        # function of a profile
    number_format: str | None
    meaning: str
    width: float = 14


def _versus(value, base):
    return value / base - 1 if value and base else None


def _flip(attribute):
    return lambda p: getattr(p.flip, attribute) if p.flip else None


def _summary(key):
    return lambda p: p.book.summary[key]


MARKET_COLUMNS = [
    Column("Product ID", lambda p: p.product_id, None, "Hypixel's Bazaar product ID.", 30),
    Column("Name", lambda p: p.name, None, "Item name.", 30),
    Column("Lowest offer", lambda p: p.ask, COINS,
           "Lowest sell offer, per unit: what buying instantly costs."),
    Column("Highest order", lambda p: p.bid, COINS,
           "Highest buy order, per unit: what selling instantly pays before tax."),
    Column("Flip profit", _flip("profit"), COINS,
           "Coins per unit after tax, buying 0.1 above the highest order and selling 0.1 "
           "below the lowest offer."),
    Column("Flip return", lambda p: p.flip.return_rate if p.flip else None, PERCENT,
           "Flip profit divided by the buy price."),
    Column("Instant buys/h", lambda p: p.instant_buys_per_hour, RATE,
           "Units bought instantly per hour, 7-day average. Sell offers fill from these."),
    Column("Instant sells/h", lambda p: p.instant_sells_per_hour, RATE,
           "Units sold instantly per hour, 7-day average. Buy orders fill from these."),
    Column("Offers at top", _summary("ask_orders_top"), UNITS,
           "Number of sell offers at the lowest price."),
    Column("Offers within 1%", _summary("ask_orders_1pct"), UNITS,
           "Number of sell offers within 1% of the lowest price."),
    Column("Orders at top", _summary("bid_orders_top"), UNITS,
           "Number of buy orders at the highest price."),
    Column("Orders within 1%", _summary("bid_orders_1pct"), UNITS,
           "Number of buy orders within 1% of the highest price."),
    Column("Offer units within 1%", _summary("ask_units_1pct"), UNITS,
           "Units in sell offers within 1% of the lowest price."),
    Column("Order units within 1%", _summary("bid_units_1pct"), UNITS,
           "Units in buy orders within 1% of the highest price."),
    Column("Offer units total", _summary("ask_units_total"), UNITS,
           "Units in all sell offers."),
    Column("Order units total", _summary("bid_units_total"), UNITS,
           "Units in all buy orders."),
    Column("Offer changes/h", lambda p: p.ask_changes_per_hour, RATE,
           "How often the lowest offer changed per hour over the last 7 days, from 5-minute "
           "quotes. A lower bound, because faster changes fall between quotes. Blank without "
           "5-minute history."),
    Column("Order changes/h", lambda p: p.bid_changes_per_hour, RATE,
           "The same for the highest order."),
    Column("3-day offer", lambda p: p.baseline3.ask, COINS,
           "Median of the daily median lowest offer over the 3 completed days before today."),
    Column("3-day order", lambda p: p.baseline3.bid, COINS,
           "The same for the highest order."),
    Column("7-day offer", lambda p: p.baseline7.ask, COINS,
           "Median of the daily median lowest offer over the 7 completed days before today."),
    Column("7-day order", lambda p: p.baseline7.bid, COINS,
           "The same for the highest order."),
    Column("Days of history", lambda p: p.baseline7.days, UNITS,
           "How many of the 7 completed days before today had quotes."),
    Column("vs 3-day", lambda p: _versus(p.mid, p.baseline3.mid), PERCENT,
           "Today's midpoint against the 3-day midpoint."),
    Column("vs 7-day", lambda p: p.deviation, PERCENT,
           "Today's midpoint against the 7-day midpoint."),
    Column("Usual daily move", lambda p: p.volatility, PERCENT,
           "Standard deviation of day-to-day midpoint changes over the history window. "
           "Needs at least three day-to-day changes."),
    Column("Move in daily moves", lambda p: p.sigmas, DECIMAL,
           "vs 7-day divided by the usual daily move. Beyond the spike size on Settings, "
           "the price is flagged as a spike or dip."),
    Column("Realistic offer", lambda p: p.realistic_ask, COINS,
           "The lowest offer once the thin-top window of instant buys has used up the "
           "listings in front of it."),
    Column("Realistic order", lambda p: p.realistic_bid, COINS,
           "The highest order once the thin-top window of instant sells has used up the "
           "listings in front of it."),
    Column("Break-even drop", _flip("break_even_drop"), PERCENT,
           "How far the sale price can fall before the flip stops making money."),
    Column("NPC sell price", lambda p: p.npc_price, COINS,
           "What an NPC pays per unit, untaxed. Some are placeholders, such as 1 coin."),
    Column("Forge hours", lambda p: p.forge_hours, DECIMAL,
           "Forge time for you now, with Quick Forge and the mayor's perk. Blank if the Forge "
           "doesn't make this item."),
    Column("5-minute history days", lambda p: p.dense_days, DECIMAL,
           "Days of 5-minute quotes from Skytrack. Items on the watched list get about 35."),
    Column("Warnings", lambda p: " ".join(p.highlights + p.flags), None,
           "Wide spreads worth a look, then warnings about the price itself: thin tops, "
           "spikes, empty sides.", 80),
]


# The Item tab and the website's Item page share this layout: sections of
# (name, label, source, number format, note). A source is a Market column header
# or a figure derived from the quantity: ("per", line) divides the quantity by that
# line's value ("no trades" at zero), ("times", line) multiplies it, and ("orders",)
# is the buy orders the quantity needs.
ITEM_LAYOUT = [
    ("Prices", [
        ("ask", "Lowest sell offer", "Lowest offer", COINS, None),
        ("bid", "Highest buy order", "Highest order", COINS, None),
        ("realistic_ask", "Realistic offer", "Realistic offer", COINS,
         "After the thin-top window of instant buys"),
        ("realistic_bid", "Realistic order", "Realistic order", COINS,
         "After the thin-top window of instant sells"),
        ("ask3", "3-day offer", "3-day offer", COINS, None),
        ("bid3", "3-day order", "3-day order", COINS, None),
        ("ask7", "7-day offer", "7-day offer", COINS, None),
        ("bid7", "7-day order", "7-day order", COINS, None),
        ("vs3", "vs 3-day", "vs 3-day", PERCENT, "Today's midpoint"),
        ("vs7", "vs 7-day", "vs 7-day", PERCENT, None),
        ("move", "Usual daily move", "Usual daily move", PERCENT, None),
    ]),
    ("Flow for your quantity", [
        ("buys", "Instant buys per hour", "Instant buys/h", RATE, "Your sell offers fill from these"),
        ("sells", "Instant sells per hour", "Instant sells/h", RATE, "Your buy orders fill from these"),
        ("buy_time", "Buy-order time (hours)", ("per", "sells"), DECIMAL,
         "Best case: holding #1 and taking every instant sell"),
        ("sell_time", "Sell-offer time (hours)", ("per", "buys"), DECIMAL,
         "Best case: holding #1 and taking every instant buy"),
        ("orders", "Buy orders needed", ("orders",), UNITS, "Against your order slots on Settings"),
        ("cost", "Cost at the highest order", ("times", "bid"), COINS,
         "The cost to buy now is on the website's Item page, after Refresh prices"),
    ]),
    ("Competition", [
        ("offers_top", "Sell offers at the top", "Offers at top", UNITS, None),
        ("offers_1", "Sell offers within 1%", "Offers within 1%", UNITS, None),
        ("orders_top", "Buy orders at the top", "Orders at top", UNITS, None),
        ("orders_1", "Buy orders within 1%", "Orders within 1%", UNITS, None),
        ("ask_changes", "Offer changes per hour", "Offer changes/h", RATE,
         "Last 7 days, from 5-minute quotes. A lower bound"),
        ("bid_changes", "Order changes per hour", "Order changes/h", RATE, None),
    ]),
    ("Flip at #1", [
        ("profit", "Profit per unit", "Flip profit", COINS,
         "After tax, 0.1 inside the top order and offer"),
        ("profit_total", "Profit for your quantity", ("times", "profit"), COINS, None),
        ("return", "Return", "Flip return", PERCENT, None),
        ("break_even", "Break-even drop", "Break-even drop", PERCENT,
         "How far the sale price can fall first"),
        ("npc", "NPC sell price", "NPC sell price", COINS, "Untaxed; some are placeholders"),
        ("forge", "Forge hours for you", "Forge hours", DECIMAL, None),
    ]),
    ("Warnings", [
        ("warnings", "Market", "Warnings", None, None),
    ]),
]

HISTORY_COLUMNS = [
    ("Product ID", None, "Hypixel's Bazaar product ID.", 30),
    ("Name", None, "Item name.", 30),
    ("Date", DATE, "UTC day.", 12),
    ("Offer", COINS, "Median lowest offer that day.", 14),
    ("Order", COINS, "Median highest order that day.", 14),
    ("Midpoint", COINS, "Median of (offer + order) / 2 that day.", 14),
    ("Quotes", UNITS, "Quotes behind the medians: about 288 a day from Skytrack, otherwise "
                      "one per update.", 10),
    ("Lookup key", None, "Product ID and the date's serial number, for the Item tab's chart.", 30),
]

RECIPE_COLUMNS = [
    ("Recipe", UNITS, "Recipe number. A recipe has one row per input.", 9),
    ("Output ID", None, "What the recipe makes.", 30),
    ("Output name", None, "", 30),
    ("Kind", None, "forge or crafting.", 10),
    ("Output count", UNITS, "Units made per recipe.", 8),
    ("Base hours", DECIMAL, "Forge time before any reduction.", 10),
    ("Hours for you", DECIMAL, "Forge time with Quick Forge and the mayor's perk.", 10),
    ("Requirement", None, "Unlock requirement as NEU lists it. Everything counts as unlocked.", 16),
    ("Input ID", None, "One input. SKYBLOCK_COIN is a coin cost.", 30),
    ("Input name", None, "", 30),
    ("Input count", UNITS, "Units of this input per recipe.", 10),
    ("Input lowest offer", COINS, "Buying the input instantly, per unit. Blank if it isn't on "
                                  "the Bazaar.", 14),
    ("Input highest order", COINS, "The input's highest buy order, per unit.", 14),
    ("Output lowest offer", COINS, "The output's lowest sell offer, per unit.", 14),
    ("Output highest order", COINS, "The output's highest buy order, per unit.", 14),
]


# Reading back --------------------------------------------------------------

def read_inputs(path):
    """What the user typed into an existing workbook. Raises if it can't be read."""
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        if SETTINGS not in book.sheetnames:
            raise ValueError("it has no Settings tab")
        inputs = Inputs()
        for row in book[SETTINGS].iter_rows(values_only=True):
            cells = list(row) + [None] * KEY_COLUMN
            key = cells[KEY_COLUMN - 1]
            if inputs.watched is not None:
                if cells[0] is not None and str(cells[0]).strip():
                    inputs.watched.append(str(cells[0]).strip())
            elif key == WATCH_KEY:
                inputs.watched = []
            elif isinstance(key, str) and key in FIELDS:
                inputs.settings[key] = cells[1]
        if "Item" in book.sheetnames:
            rows = book["Item"].iter_rows(min_row=3, max_row=4, min_col=2, max_col=2,
                                          values_only=True)
            values = [row[0] for row in rows] + [None, None]
            inputs.item, inputs.quantity = values[0], values[1]
        return inputs
    finally:
        book.close()


# Building ------------------------------------------------------------------

def local_time(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")


def serial(day):
    """A date's serial number in spreadsheet apps (1900 date system)."""
    return (day - EXCEL_EPOCH).days


def build(report):
    book = Workbook()
    today = book.active
    today.title = "Today"
    flip = book.create_sheet("Flip")
    make = book.create_sheet("Make")
    item = book.create_sheet("Item")
    settings_sheet = book.create_sheet(SETTINGS)
    market = book.create_sheet("Market")
    history_sheet = book.create_sheet("History")
    recipes = book.create_sheet("Recipes")
    about = book.create_sheet("About")

    profiles = sorted(report.profiles, key=lambda p: (p.name.lower(), p.product_id))
    setting_cells = write_settings(settings_sheet, report)
    market_rows = write_market(market, profiles)
    history_rows = write_history(history_sheet, profiles, report)
    write_recipes(recipes, report)
    write_item(item, report, market_rows, history_rows, setting_cells)
    lists.write_flip(flip, report)
    lists.write_make(make, report)
    write_today(today, report)
    write_about(about)
    book.active = 0
    return book


def _title(sheet, text, note=None):
    sheet["A1"] = text
    sheet["A1"].font = TITLE_FONT
    if note:
        sheet["A2"] = note
        sheet["A2"].font = NOTE_FONT


def _widths(sheet, widths):
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width


def _table(sheet, headers, rows, formats, freeze="B2"):
    """A plain table from A1: one header row, then values. For the data tabs."""
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = HEADER_FONT
    for values in rows:
        sheet.append(values)
    for index, number_format in enumerate(formats, start=1):
        if number_format:
            for (cell,) in sheet.iter_rows(min_row=2, min_col=index, max_col=index):
                cell.number_format = number_format
    sheet.freeze_panes = freeze
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(sheet.max_row, 2)}"


def write_settings(sheet, report):
    """The Settings tab. Returns {key: absolute cell reference} for formulas."""
    _title(sheet, "Settings",
           "Change the yellow cells, save, close the workbook and run update again. "
           "update reads this tab first and keeps it as you left it.")
    sheet.append([])
    sheet.append(["Setting", "Value", "What it means", "Key"])
    for cell in sheet[sheet.max_row]:
        cell.font = HEADER_FONT
    defaults = Settings()
    cells = {}
    for section, fields in SECTIONS:
        sheet.append([section])
        sheet.cell(sheet.max_row, 1).font = SECTION_FONT
        for spec in fields:
            raw = report.inputs.settings.get(spec.key)
            value = getattr(defaults, spec.key) if raw is None or raw == "" else raw
            sheet.append([spec.label, value, spec.help, spec.key])
            row = sheet.max_row
            value_cell = sheet.cell(row, 2)
            value_cell.fill = INPUT_FILL
            value_cell.alignment = Alignment(horizontal="right")
            value_cell.number_format = {"fraction": SETTING_PERCENT, "int": UNITS,
                                        "number": "#,##0.##"}.get(spec.kind, "General")
            sheet.cell(row, KEY_COLUMN).font = QUIET_FONT
            cells[spec.key] = f"{SETTINGS}!$B${row}"

    sheet.append([])
    sheet.append(["Watched items", "Found as", "Name or product ID, one per row. These get "
                  "about 35 days of 5-minute history from Skytrack, which the competition and "
                  "risk figures need. Each one adds about a second to update.", WATCH_KEY])
    row = sheet.max_row
    sheet.cell(row, 1).font = SECTION_FONT
    sheet.cell(row, 2).font = HEADER_FONT
    sheet.cell(row, KEY_COLUMN).font = QUIET_FONT
    names = {p.product_id: p.name for p in report.profiles}
    for text, product_id in report.watched:
        found = names.get(product_id, product_id) if product_id else "Not on the Bazaar"
        sheet.append([text, found])
        sheet.cell(sheet.max_row, 1).fill = INPUT_FILL
        sheet.cell(sheet.max_row, 2).font = NOTE_FONT
    for _ in range(10):
        sheet.append([None])
        sheet.cell(sheet.max_row, 1).fill = INPUT_FILL
    _widths(sheet, [32, 16, 100, 26])
    sheet.freeze_panes = "A5"
    return cells


def write_market(sheet, profiles):
    """The Market tab. Returns the last data row."""
    rows = []
    for profile in profiles:
        rows.append([column.value(profile) for column in MARKET_COLUMNS])
    _table(sheet, [column.header for column in MARKET_COLUMNS], rows,
           [column.number_format for column in MARKET_COLUMNS], freeze="C2")
    _widths(sheet, [column.width for column in MARKET_COLUMNS])
    return len(rows) + 1


def history_days(report):
    """The UTC days the History tab and the Item chart cover, oldest first."""
    if report.profiles:
        last = history.utc_day(max(p.book.snapshot_ms for p in report.profiles))
    else:
        last = history.utc_day(report.built_ms)
    count = report.settings.volatility_days
    return [last - timedelta(days=offset) for offset in range(count - 1, -1, -1)]


def write_history(sheet, profiles, report):
    """The History tab: daily medians per product. Returns the last data row."""
    days = set(history_days(report))
    rows = []
    for profile in sorted(profiles, key=lambda p: p.product_id):
        for day, figures in profile.days.items():
            if day in days:
                rows.append([profile.product_id, profile.name, day, figures.ask, figures.bid,
                             figures.mid, figures.samples,
                             f"{profile.product_id}|{serial(day)}"])
    _table(sheet, [header for header, *_ in HISTORY_COLUMNS], rows,
           [number_format for _, number_format, *_ in HISTORY_COLUMNS], freeze="C2")
    _widths(sheet, [width for *_, width in HISTORY_COLUMNS])
    return len(rows) + 1


def write_recipes(sheet, report):
    prices = {p.product_id: (p.ask, p.bid) for p in report.profiles}
    prices[COINS_ID] = (1.0, 1.0)
    names = dict(report.names)
    names[COINS_ID] = "Coins"
    mayor = mayor_reduction(report)
    rows = []
    for recipe in report.recipes:
        base = recipe["duration_s"] / 3600 if recipe["duration_s"] else None
        yours = forge_hours(recipe["duration_s"], report.settings.quick_forge, mayor) \
            if recipe["duration_s"] else None
        output_price = prices.get(recipe["output_id"], (None, None))
        input_price = prices.get(recipe["input_id"], (None, None))
        rows.append([recipe["recipe_id"], recipe["output_id"],
                     names.get(recipe["output_id"], recipe["output_id"]), recipe["kind"],
                     recipe["output_count"], base, yours, recipe["requirement"],
                     recipe["input_id"], names.get(recipe["input_id"], recipe["input_id"]),
                     recipe["count"], *input_price, *output_price])
    _table(sheet, [header for header, *_ in RECIPE_COLUMNS], rows,
           [number_format for _, number_format, *_ in RECIPE_COLUMNS], freeze="D2")
    _widths(sheet, [width for *_, width in RECIPE_COLUMNS])


def mayor_reduction(report):
    return mayor_forge_reduction(report.mayor["perks"]) if report.mayor else 0.0


def write_item(sheet, report, market_last, history_last, setting_cells):
    """The Item tab: lookups into Market and History for the item typed in B3."""
    _title(sheet, "Item", "Type an item name or product ID in the yellow cell, and a quantity "
                          "below it. Names must match the Market tab; capitals don't matter.")
    letters = {column.header: get_column_letter(index)
               for index, column in enumerate(MARKET_COLUMNS, start=1)}

    def market_range(header):
        letter = letters[header]
        return f"Market!${letter}$2:${letter}${max(market_last, 2)}"

    default_item = report.inputs.item
    if default_item in (None, ""):
        watched = [product for _, product in report.watched if product]
        default_item = watched[-1] if watched else "PERFECT_RUBY_GEM"
    names = {p.product_id: p.name for p in report.profiles}
    default_item = names.get(default_item, default_item)
    quantity = report.inputs.quantity if report.inputs.quantity not in (None, "") else 1

    sheet["A3"], sheet[ITEM_CELL] = "Item", default_item
    sheet["A4"], sheet[QUANTITY_CELL] = "Quantity", quantity
    for cell in (ITEM_CELL, QUANTITY_CELL):
        sheet[cell].fill = INPUT_FILL
        sheet[cell].font = HEADER_FONT
    sheet[QUANTITY_CELL].number_format = UNITS
    sheet["A6"] = "Market row"
    sheet["B6"] = (f'=IFERROR(MATCH($B$3,{market_range("Name")},0),'
                   f'IFERROR(MATCH($B$3,{market_range("Product ID")},0),""))')
    sheet["A7"] = "Product ID"
    sheet["B7"] = f'=IF($B$6="","",INDEX({market_range("Product ID")},$B$6))'
    sheet["A5"] = "Status"
    sheet["B5"] = ('=IF($B$3="","Type an item name or product ID.",IF($B$6="",'
                   '"No Bazaar product has that name or ID. Check the spelling on the Market tab.",'
                   'IF(ISNUMBER($B$4),"","Quantity should be a number.")))')
    for cell in ("A6", "B6", "A7", "B7"):
        sheet[cell].font = QUIET_FONT

    row = 9
    cells = {}

    def section(title):
        nonlocal row
        sheet.cell(row, 1, title).font = SECTION_FONT
        row += 1

    def line(name, label, formula, number_format=None, note=None):
        nonlocal row
        sheet.cell(row, 1, label)
        cell = sheet.cell(row, 2, formula)
        if number_format:
            cell.number_format = number_format
        cell.alignment = Alignment(horizontal="right")
        if note:
            sheet.cell(row, 3, note).font = NOTE_FONT
        cells[name] = f"$B${row}"
        row += 1

    def lookup(header, blank="n/a"):
        target = f"INDEX({market_range(header)},$B$6)"
        return f'=IF($B$6="","",IF({target}="","{blank}",{target}))'

    def derived(expression):
        return f'=IF($B$6="","",IFERROR({expression},"n/a"))'

    q = f"${QUANTITY_CELL[0]}${QUANTITY_CELL[1:]}"
    for title, item_lines in ITEM_LAYOUT:
        section(title)
        for name, label, source, number_format, note in item_lines:
            if isinstance(source, str):
                formula = lookup(source, blank="None" if name == "warnings" else "n/a")
            elif source[0] == "per":
                formula = derived(f'IF({cells[source[1]]}>0,{q}/{cells[source[1]]},"no trades")')
            elif source[0] == "times":
                formula = derived(f"{q}*{cells[source[1]]}")
            else:
                formula = derived(f'ROUNDUP({q}/{setting_cells["max_units_per_buy_order"]},0)')
            line(name, label, formula, number_format, note)
        if title == "Warnings":
            sheet.cell(row - 1, 2).alignment = Alignment(horizontal="left")
        else:
            row += 1
    # Chart data: daily medians for the chosen item, looked up from History.
    days = history_days(report)
    key_range = f"History!$H$2:$H${max(history_last, 2)}"
    sheet["E8"] = "Daily medians for the chart"
    sheet["E8"].font = SECTION_FONT
    headers = ["Day number", "Date", "Offer", "Order"]
    for offset, header in enumerate(headers):
        sheet.cell(9, 5 + offset, header).font = HEADER_FONT
    for index, day in enumerate(days):
        r = 10 + index
        sheet.cell(r, 5, serial(day)).font = QUIET_FONT
        sheet.cell(r, 6, f"=E{r}").number_format = DATE
        for column, source in ((7, "D"), (8, "E")):
            sheet.cell(r, column,
                       f'=IFERROR(INDEX(History!${source}$2:${source}${max(history_last, 2)},'
                       f'MATCH($B$7&"|"&E{r},{key_range},0)),NA())').number_format = COINS
    last = 9 + len(days)

    chart = LineChart()
    chart.title = "Daily median offer and order"
    chart.y_axis.title = "Coins"
    chart.y_axis.number_format = "#,##0"
    chart.x_axis.number_format = "mm-dd"
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.height, chart.width = 9, 22
    chart.add_data(Reference(sheet, min_col=7, max_col=8, min_row=9, max_row=last),
                   titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=6, min_row=10, max_row=last))
    sheet.add_chart(chart, f"A{row + 2}")

    _widths(sheet, [28, 18, 48, 2, 11, 11, 13, 13])
    sheet.freeze_panes = "A5"


def write_today(sheet, report):
    snapshot_ms = max((p.book.snapshot_ms for p in report.profiles), default=None)
    note = f"Built {local_time(report.built_ms)}"
    if snapshot_ms:
        note += f" from Bazaar prices of {local_time(snapshot_ms)}"
    _title(sheet, "SkyBlock Bazaar: today", note + ". Times are your computer's local time.")
    row = 4

    def heading(text):
        nonlocal row
        sheet.cell(row, 1, text).font = SECTION_FONT
        row += 1

    def text(value, font=None):
        nonlocal row
        cell = sheet.cell(row, 1, value)
        if font:
            cell.font = font
        row += 1

    failed = [result for result in report.results if not result.ok]
    warnings = [f"{result.source} failed: {result.message}" for result in failed] + report.problems
    if warnings:
        heading("Warnings")
        for warning in warnings:
            text(warning)
        row += 1

    row = lists.write_today_lists(sheet, row, report)

    heading("Mayor")
    mayor = report.mayor
    if mayor:
        text(mayor["mayor"] + (f", minister {mayor['minister']}" if mayor["minister"] else ""))
        for perk in mayor["perks"]:
            # Text stored before game icons were stripped at parse time still has them.
            text(f"{clean_text(perk['name'])} ({perk['holder']}): "
                 f"{clean_text(perk['description'])}", NOTE_FONT)
        reduction = mayor_reduction(report)
        quick = report.settings.quick_forge
        factor = (1 - quick) * (1 - reduction)
        perfect = forge_hours(PERFECT_GEM_SECONDS, quick, reduction)
        text(f"Forge times now: {factor:.3g} of base (Quick Forge {quick:.0%}, mayor "
             f"{reduction:.0%}). A Perfect gemstone takes {_clock(perfect)}.")
        election = mayor.get("current_election")
        if election:
            candidates = ", ".join(candidate["name"] for candidate in election["candidates"])
            text(f"An election is running: {candidates}.")
    else:
        text("No mayor data yet.")
    row += 1

    heading("Watched items")
    headers = [header for header, _ in WATCHED_COLUMNS]
    formats = [number_format for _, number_format in WATCHED_COLUMNS]
    for column, header in enumerate(headers, start=1):
        sheet.cell(row, column, header).font = HEADER_FONT
    row += 1
    for values in watched_rows(report):
        for column, (value, number_format) in enumerate(zip(values, formats), start=1):
            cell = sheet.cell(row, column, value)
            if number_format:
                cell.number_format = number_format
        row += 1
    row += 1

    heading("Data")
    for column, header in enumerate(["Source", "Fetched", "Age", "This run"], start=1):
        sheet.cell(row, column, header).font = HEADER_FONT
    row += 1
    for source, fetched_ms, detail in freshness(report):
        sheet.cell(row, 1, source)
        sheet.cell(row, 2, local_time(fetched_ms) if fetched_ms else "never")
        sheet.cell(row, 3, duration((report.built_ms - fetched_ms) / 3_600_000)
                   if fetched_ms else "")
        sheet.cell(row, 4, detail)
        row += 1
    _widths(sheet, [lists.ACTION_WIDTH] + [14] * 7 + [lists.WARNINGS_WIDTH + 30])
    sheet.freeze_panes = "A3"


WATCHED_COLUMNS = [("Item", None), ("Lowest offer", COINS), ("Highest order", COINS),
                   ("vs 3-day", PERCENT), ("vs 7-day", PERCENT), ("Usual daily move", PERCENT),
                   ("Flip profit", COINS), ("Days of history", UNITS), ("Warnings", None)]


def watched_rows(report):
    """One row of WATCHED_COLUMNS values per watched item that is on the Bazaar."""
    by_id = {p.product_id: p for p in report.profiles}
    rows = []
    for _, product_id in report.watched:
        profile = by_id.get(product_id)
        if profile:
            rows.append([profile.name, profile.ask, profile.bid,
                         _versus(profile.mid, profile.baseline3.mid), profile.deviation,
                         profile.volatility, profile.flip.profit if profile.flip else None,
                         profile.baseline7.days, " ".join(profile.warnings)])
    return rows


def _clock(hours):
    minutes = round(hours * 60)
    return f"{minutes // 60}h {minutes % 60:02d}m"


def freshness(report):
    """(source, fetched_ms, what happened this run) for the Today tab."""
    results = {result.source: result for result in report.results}

    def outcome(name):
        result = results.get(name)
        if result is None:
            return "Not fetched this run"
        return result.message if result.ok else f"FAILED: {result.message}"

    snapshot_ms = max((p.book.snapshot_ms for p in report.profiles), default=None)
    rows = [("Bazaar prices", snapshot_ms, outcome("Bazaar")),
            ("Mayor", report.sources.get("mayor", (None,))[0], outcome("Mayor")),
            ("Items", report.sources.get("items", (None,))[0], outcome("Items")),
            ("Recipes (NEU)", report.sources.get("neu", (None,))[0], outcome("Recipes"))]
    watched = [product for _, product in report.watched if product]
    if watched:
        fetched = [report.sources.get(f"skytrack:{product}", (None,))[0] for product in watched]
        missing = sum(ms is None for ms in fetched)
        oldest = min((ms for ms in fetched if ms), default=None)
        run = [results.get(f"Skytrack {product}") for product in watched]
        failed = [result for result in run if result and not result.ok]
        detail = f"{len(watched)} watched items"
        if missing:
            detail += f", {missing} never fetched"
        if failed:
            detail += ". FAILED: " + "; ".join(f"{r.source[9:]}: {r.message}" for r in failed)
        rows.append(("Skytrack history (oldest)", oldest, detail))
    return rows


def write_about(sheet):
    _title(sheet, "About this workbook",
           "Every figure is calculated by `skyblock update` and written as a value. Change "
           "assumptions on the Settings tab, then run update again.")
    sheet.append([])
    sheet.append(["Tab", "Column", "Meaning"])
    for cell in sheet[sheet.max_row]:
        cell.font = HEADER_FONT
    for row in about_rows():
        sheet.append(list(row))
    _widths(sheet, [26, 24, 120])
    sheet.freeze_panes = "A5"


def about_rows():
    """(tab, column, meaning) rows explaining every tab and column, for About pages."""
    rows = [
        ("Today", "", "Warnings, the top rows of every list, the mayor and Forge times, watched "
                      "items and data freshness."),
        ("Flip", "", "Active and patient flips."),
        ("Make", "", "Forge recipes with their material routes, then crafts and book combining."),
        ("Item", "", "Type an item to see its prices, flow, competition, flip and 30-day chart."),
        ("Settings", "", "Your assumptions and watched items. Kept across rebuilds."),
    ]
    for spec in lists.SPECS.values():
        for header, _, _, meaning in spec.columns:
            rows.append((spec.title, header, meaning))
    rows.append(("Every list", "Warnings", "Market warnings for the item, such as spikes or a "
                 "thin top, and missing history."))
    rows.append(("Every list", "Reason", "What to do, in a sentence."))
    rows += [("Market", column.header, column.meaning) for column in MARKET_COLUMNS]
    rows += [("History", header, meaning) for header, _, meaning, _ in HISTORY_COLUMNS]
    rows += [("Recipes", header, meaning) for header, _, meaning, _ in RECIPE_COLUMNS]
    return rows
