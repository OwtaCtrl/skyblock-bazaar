"""The strategy lists on the Flip, Make and Today tabs.

Every list has the same shape: Action, seven numeric columns in a fixed order
(the strategy's ranking measure, profit, capital, best-case time, flow,
today's price against its 7-day level, break-even drop), Warnings and Reason. Strategy-specific detail
columns follow, grouped and collapsed. Today shows the first few rows of each
list with the same columns.

On the website a list can also have a lead column right after Action: the Forge
list shows each job's Forge time there. The workbook keeps the shared layout,
with Forge hours among the detail columns.
"""

from dataclasses import dataclass

from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .fmt import duration

COINS = "#,##0"
DECIMAL = "0.00"
HOURS = "0.0"
RATE = "#,##0.0"
PERCENT = "0.0%"
UNITS = "#,##0"
SECTION_FONT = Font(bold=True, size=12)
HEADER_FONT = Font(bold=True)
NOTE_FONT = Font(italic=True, color="666666")
HIGHLIGHT_FILL = PatternFill("solid", fgColor="E2EFDA")   # light green: a wide spread
HIGHLIGHT_NOTE = "Green rows have an unusually wide spread: worth a look, and it may not last."

ACTION_WIDTH, WARNINGS_WIDTH, REASON_WIDTH = 46, 50, 70
FIXED = 10   # Action, seven figures, Warnings, Reason


@dataclass(frozen=True)
class ListSpec:
    key: str
    title: str
    note: str
    columns: tuple   # seven (header, function of a row, number format, meaning)
    lead: tuple | None = None   # website only: (header, function of a row giving text, meaning)


def _detail(name):
    return lambda row: row.details.get(name)


SHARED_RISK = ("Break-even drop", lambda r: r.risk, PERCENT,
               "How far the sale price can fall before the action stops making money.")
SHARED_TREND = ("vs 7-day", lambda r: r.deviation, PERCENT,
                "Today's midpoint against its 7-day level. High means the price may be peaking.")
SHARED_TREND_MADE = ("vs 7-day", lambda r: r.deviation, PERCENT,
                     "The output's midpoint today against its 7-day level. High means it may be "
                     "peaking, and a return to normal cuts the profit.")

FORGE = ListSpec(
    "forge", "Forge",
    "Ranked by coins per Forge-slot hour. Inputs bought with buy orders and the output sold "
    "with a sell offer, both at #1, after tax. Crystals are free. Each input uses its cheapest "
    "route that fits your order slots (see Material routes below).",
    (("Coins per slot-hour", lambda r: r.rank, COINS,
      "Profit per job divided by Forge time plus the minutes per job on Settings."),
     ("Profit per job", lambda r: r.profit, COINS, "Coins per job after tax."),
     ("Input cost per job", lambda r: r.capital, COINS, "Coins tied up per job."),
     ("Material time (h)", lambda r: r.hours, HOURS,
      "Best case to fill the buy orders for one batch (one job per Forge slot), holding #1."),
     ("Output bought/h", lambda r: r.flow, RATE,
      "Units of the output bought instantly per hour. Your sell offers fill from these."),
     SHARED_TREND_MADE,
     SHARED_RISK),
    lead=("Forge time", lambda r: duration(r.details.get("Forge hours")),
          "Time in the Forge per job, with Quick Forge as set and the current mayor."))

CRAFT = ListSpec(
    "craft", "Crafting and book combining",
    "Ranked by hourly profit capacity: profit per craft times the crafts instant buyers take "
    "per hour. Inputs bought with buy orders and the output sold with a sell offer, both at #1, "
    "after tax.",
    (("Profit capacity/h", lambda r: r.rank, COINS,
      "Profit per craft times crafts bought per hour: the most a #1 holder could make."),
     ("Profit per craft", lambda r: r.profit, COINS, "Coins per craft after tax."),
     ("Input cost", lambda r: r.capital, COINS, "Coins tied up per craft."),
     ("Best-case time (h)", lambda r: r.hours, HOURS,
      "Best case to fill the inputs' buy orders and sell one craft, holding #1."),
     ("Crafts bought/h", lambda r: r.flow, RATE,
      "Crafts' worth of the output bought instantly per hour."),
     SHARED_TREND_MADE,
     SHARED_RISK))

ACTIVE = ListSpec(
    "active", "Active flips",
    "Ranked by hourly profit capacity: profit per unit times the units per hour on the slower "
    "side. That is what holding #1 on both sides would make with no competition. Many rivals "
    "and frequent top changes mean you will get less.",
    (("Profit capacity/h", lambda r: r.rank, COINS,
      "Profit per unit times units per hour on the slower side."),
     ("Profit per unit", lambda r: r.profit, RATE, "Coins per unit after tax."),
     ("Capital for an hour", lambda r: r.capital, COINS,
      "Buy-order cost of one hour's units on the slower side."),
     ("Round trip (min)", lambda r: r.hours * 60 if r.hours is not None else None, RATE,
      "Best case in minutes to buy and then sell one unit, holding #1."),
     ("Units/h, slower side", lambda r: r.flow, RATE,
      "Instant trades per hour on the side that fills more slowly."),
     SHARED_TREND,
     SHARED_RISK))

PATIENT = ListSpec(
    "patient", "Patient flips",
    "Ranked by profit per unit at a conservative exit: the lowest of today's offer and the "
    "3-day and 7-day offer levels. Bid at most the highest bid to keep your minimum profit.",
    (("Profit per unit", lambda r: r.rank, COINS,
      "Coins per unit after tax, buying at #1 now and selling at the conservative exit."),
     ("Highest bid", _detail("Highest bid"), COINS,
      "The most you can bid and still make your minimum profit at the conservative exit."),
     ("Buy order now", lambda r: r.capital, COINS, "Your buy order at #1 today."),
     ("Round trip (h)", lambda r: r.hours, HOURS,
      "Best case to buy and then sell one unit, holding #1."),
     ("Units/h, slower side", lambda r: r.flow, DECIMAL,
      "Instant trades per hour on the side that fills more slowly."),
     SHARED_TREND,
     SHARED_RISK))

SPECS = {spec.key: spec for spec in (ACTIVE, PATIENT, FORGE, CRAFT)}

ROUTE_COLUMNS = [
    ("Forge recipe", None, 34), ("Input", None, 30), ("Buy", None, 30),
    ("Units for a batch", UNITS, 14), ("Cost per job", COINS, 14), ("vs buying the input", COINS, 14),
    ("Buy orders", UNITS, 10), ("Inventory loads", UNITS, 10), ("Handling minutes", UNITS, 10),
    ("Buy time (h)", HOURS, 10), ("Used", None, 8), ("Fits your slots", None, 10),
]


def route_table(report, limit=None):
    """(output product ID, ROUTE_COLUMNS values) for every material route of the first `limit`
    Forge rows (all of them if None), in Forge-list order."""
    plans = report.plans
    names = {**report.names, **{p.product_id: p.name for p in report.profiles}}
    listed = {item.product_id for item in plans.forge[:limit]}
    order = {item.product_id: index for index, item in enumerate(plans.forge)}
    uses = sorted((u for u in plans.routes if u.recipe_output in listed),
                  key=lambda u: (order[u.recipe_output], u.route.target, u.cost_per_job))
    direct = {(u.recipe_output, u.route.target): u.cost_per_job
              for u in plans.routes if not u.route.crafted}
    rows = []
    for use in uses:
        saving = direct.get((use.recipe_output, use.route.target))
        rows.append((use.recipe_output, [
            names.get(use.recipe_output, use.recipe_output),
            names.get(use.route.target, use.route.target),
            names.get(use.route.tier, use.route.tier) + (" (crafted up)" if use.route.crafted else ""),
            use.units_bought, use.cost_per_job,
            use.cost_per_job - saving if saving is not None else None,
            use.buy_orders, use.trips, use.minutes, use.buy_hours,
            "Yes" if use.chosen else "", "Yes" if use.fits else "No"]))
    return rows


def route_rows(report):
    """ROUTE_COLUMNS values for every material route of the Forge rows that are listed."""
    return [values for _, values in route_table(report, report.settings.list_rows)]


def capital_needs(key, row):
    """(least capital to do the row once, capital for its full hourly rate or None).

    The website hides rows that need more than the capital you type in, and scales down
    an hourly profit capacity when an hour of trading costs more than that capital.
    Patient flips and Forge jobs aren't hourly rates: one unit or one job is the need.
    """
    if key == "active":   # capital is the buy-order cost of one hour's units
        return row.details.get("Buy order"), row.capital
    if key == "craft":    # capital is the cost of one craft
        hour = row.capital * row.flow if row.capital is not None and row.flow else None
        return row.capital, hour
    return row.capital, None


def today_selection(items, count):
    """The first `count` rows whose prices aren't in doubt, and how many flagged rows ranked above
    the last of them (all flagged rows if none qualify)."""
    clean = [item for item in items if not item.flagged]
    shown = clean[:count]
    skipped = sum(1 for item in items[:items.index(shown[-1]) if shown else len(items)]
                  if item.flagged)
    return shown, skipped


def _title(sheet, text, note):
    sheet["A1"] = text
    sheet["A1"].font = Font(bold=True, size=14)
    sheet["A2"] = note
    sheet["A2"].font = NOTE_FONT


def detail_format(name, value):
    if isinstance(value, str) or value is None:
        return None
    lowered = name.lower()
    if "return" in lowered or lowered.startswith("vs "):
        return PERCENT
    if "(h)" in lowered or "hours" in lowered:
        return HOURS
    if "/h" in lowered or "per day" in lowered:
        return RATE
    if isinstance(value, int):
        return UNITS
    return COINS


def header_row(sheet, row, spec, details=()):
    headers = ["Action"] + [column[0] for column in spec.columns] + ["Warnings", "Reason"]
    for column, header in enumerate(list(headers) + list(details), start=1):
        sheet.cell(row, column, header).font = HEADER_FONT


def write_row(sheet, row, spec, item, details=(), reason=True):
    sheet.cell(row, 1, item.action)
    for column, (_, value, number_format, _) in enumerate(spec.columns, start=2):
        cell = sheet.cell(row, column, value(item))
        cell.number_format = number_format
    sheet.cell(row, 9, " ".join(item.warnings) or None)
    if reason:
        sheet.cell(row, 10, item.reason)
    if item.highlight:
        for column in range(1, (FIXED if reason else FIXED - 1) + 1):
            sheet.cell(row, column).fill = HIGHLIGHT_FILL
    for column, name in enumerate(details, start=FIXED + 1):
        value = item.details.get(name)
        cell = sheet.cell(row, column, value)
        number_format = detail_format(name, value)
        if number_format:
            cell.number_format = number_format


def write_section(sheet, row, spec, items, limit, empty="Nothing qualifies today."):
    """A titled list starting at `row`. Returns the next free row and the detail headers."""
    sheet.cell(row, 1, spec.title).font = SECTION_FONT
    note = spec.note + (" " + HIGHLIGHT_NOTE if any(item.highlight for item in items) else "")
    sheet.cell(row + 1, 1, note).font = NOTE_FONT
    row += 2
    shown = items[:limit]
    details = list(shown[0].details) if shown else []
    header_row(sheet, row, spec, details)
    row += 1
    if not shown:
        sheet.cell(row, 1, empty).font = NOTE_FONT
        row += 1
    for item in shown:
        write_row(sheet, row, spec, item, details)
        row += 1
    if len(items) > limit:
        sheet.cell(row, 1, f"{len(items) - limit:,} more not shown. Raise Rows per list on "
                           f"Settings to see them.").font = NOTE_FONT
        row += 1
    return row + 1, len(details)


def finish(sheet, detail_count):
    """Column widths, and detail columns grouped and collapsed."""
    widths = [ACTION_WIDTH] + [13] * 7 + [WARNINGS_WIDTH, REASON_WIDTH]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    if detail_count:
        first, last = get_column_letter(FIXED + 1), get_column_letter(FIXED + detail_count)
        for index in range(FIXED + 1, FIXED + detail_count + 1):
            sheet.column_dimensions[get_column_letter(index)].width = 14
        sheet.column_dimensions.group(first, last, hidden=True, outline_level=1)
    sheet.freeze_panes = "B3"


def write_flip(sheet, report):
    _title(sheet, "Flips", "Buy with a buy order at #1 and sell with a sell offer at #1. Every "
                           "time is a best case. Detail columns are grouped after Reason: click "
                           "+ above the column letters to show them.")
    limit = report.settings.list_rows
    row, active_details = write_section(sheet, 4, ACTIVE, report.plans.active, limit)
    row, patient_details = write_section(sheet, row, PATIENT, report.plans.patient, limit)
    finish(sheet, max(active_details, patient_details))


def write_make(sheet, report):
    plans = report.plans
    _title(sheet, "Make", "Forge recipes and crafts, priced on the Bazaar. Every time is a best "
                          "case. Detail columns are grouped after Reason.")
    limit = report.settings.list_rows
    row, forge_details = write_section(sheet, 4, FORGE, plans.forge, limit)

    # Material routes: every way to source each input of the listed recipes.
    sheet.cell(row, 1, "Material routes").font = SECTION_FONT
    sheet.cell(row + 1, 1, f"For a batch of {report.settings.forge_slots} jobs. Crafted routes "
                           f"buy a lower tier and craft it up. Used marks the route in the "
                           f"Forge list: the cheapest that fits your "
                           f"{report.settings.order_slots} order slots.").font = NOTE_FONT
    row += 2
    for column, (header, _, _) in enumerate(ROUTE_COLUMNS, start=1):
        sheet.cell(row, column, header).font = HEADER_FONT
    row += 1
    for values in route_rows(report):
        for column, (value, (_, number_format, _)) in enumerate(zip(values, ROUTE_COLUMNS), start=1):
            cell = sheet.cell(row, column, value)
            if number_format and value is not None:
                cell.number_format = number_format
        row += 1
    row += 1

    craft_row = row
    row, craft_details = write_section(sheet, row, CRAFT, plans.craft, limit)
    if plans.books_left_out:
        sheet.cell(craft_row + 1, 1, CRAFT.note + f" {plans.books_left_out} book combinations "
                   "are left out because their target level's anvil cost jumps, which usually "
                   "means it only drops.").font = NOTE_FONT

    sheet.cell(row, 1, "Forge recipes that can't be priced").font = SECTION_FONT
    sheet.cell(row + 1, 1, "Listed so they stay visible. Auction House items are out of scope.") \
        .font = NOTE_FONT
    row += 2
    for column, header in enumerate(["Recipe", "Reason", "Inputs"], start=1):
        sheet.cell(row, column, header).font = HEADER_FONT
    for item in plans.forge_unpriced:
        row += 1
        sheet.cell(row, 1, item.action)
        sheet.cell(row, 2, item.reason)
        sheet.cell(row, 3, item.details.get("Inputs"))
    finish(sheet, max(forge_details, craft_details))
    for index, (_, _, width) in enumerate(ROUTE_COLUMNS[1:], start=2):
        current = sheet.column_dimensions[get_column_letter(index)].width or 13
        sheet.column_dimensions[get_column_letter(index)].width = max(current, width)


def write_today_lists(sheet, row, report):
    """The first rows of every list, for the Today tab. Returns the next free row."""
    count = report.settings.today_rows
    if not count:
        return row
    everything = report.plans.active + report.plans.patient + report.plans.forge + report.plans.craft
    if any(item.highlight and not item.flagged for item in everything):
        sheet.cell(row, 1, HIGHLIGHT_NOTE).font = NOTE_FONT
        row += 1
    for spec, items in ((ACTIVE, report.plans.active), (PATIENT, report.plans.patient),
                        (FORGE, report.plans.forge), (CRAFT, report.plans.craft)):
        shown, skipped = today_selection(items, count)
        sheet.cell(row, 1, f"Top {spec.title.lower()}").font = SECTION_FONT
        if skipped:
            sheet.cell(row, 2, f"{skipped:,} higher-ranked rows with doubtful prices are only on "
                               f"the {'Flip' if spec in (ACTIVE, PATIENT) else 'Make'} tab.") \
                .font = NOTE_FONT
        row += 1
        header_row(sheet, row, spec)
        sheet.cell(row, 10).value = None   # no Reason column on Today
        row += 1
        if not shown:
            sheet.cell(row, 1, "Nothing qualifies today.").font = NOTE_FONT
            row += 1
        for item in shown:
            write_row(sheet, row, spec, item, reason=False)
            row += 1
        row += 1
    return row
