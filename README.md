# SkyBlock Bazaar assistant

A local tool for deciding what to trade on the Hypixel SkyBlock Bazaar. It fetches prices and recipes, keeps price history in `skyblock.sqlite3`, and builds one workbook to read before playing. It only gives advice and never acts in the game. The design and build order are in [PLAN.md](PLAN.md).

## Setup

Everything installs into a virtual environment inside the project folder. Nothing goes into the global Python. The only third-party package is `openpyxl`, for writing the workbook.

On Windows:

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
```

On macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

Git ignores the environment, the databases and `outputs/`. To move the saved history to another computer, copy `skyblock.sqlite3` into the new checkout.

## Daily use

1. **Before playing:** double-click `update.bat`. It fetches prices, rebuilds `outputs\Skyblock.xlsx` and opens it. The previous workbook is kept as `Skyblock (previous).xlsx`. If anything failed, the window stays open so you can read why. To create a desktop shortcut, right-click `update.bat`, choose *Show more options*, then *Create shortcut*, and move the shortcut to the desktop.
2. **Before placing an order:** check one item against live prices, for example `.venv\Scripts\skyblock.exe check perfect ruby -q 7`.

`update` reads your Settings from the saved workbook before rebuilding it. If the workbook is open in LibreOffice, `update` stops and asks you to save and close it. Unsaved edits can't be read.

From a terminal, the same command is `.venv\Scripts\skyblock.exe update` (`.venv/bin/skyblock update` on macOS). Options:
- `--offline` rebuilds from stored data without any network requests.
- `--no-open` doesn't open the workbook afterwards.
- `--force` refetches items, recipes and history even if they are fresh.
- `--workbook PATH` builds a different file.

## The workbook

The workbook is built for LibreOffice Calc. It also opens in Google Sheets and Excel. Every figure is calculated in Python and written as a value. The only formulas are lookups on the Item tab.

| Tab | What it shows |
|---|---|
| **Today** | Warnings, the top rows of every list below, the mayor with the Forge times that apply now, your watched items against their 3-day and 7-day levels, and when each data source was last fetched |
| **Flip** | Active flips, ranked by hourly profit capacity, and patient flips, ranked by profit per unit at a conservative exit with the highest bid that keeps your minimum profit |
| **Make** | Forge recipes ranked by coins per Forge-slot hour, every material route for their inputs (such as Flawed gems crafted up into Flawless), crafts and book combining ranked by hourly profit capacity, and the Forge recipes that can't be priced |
| **Item** | Type an item name or product ID in the yellow cell, and a quantity below it. Shows prices, flow and best-case fill times for that quantity, competition, the flip at #1 and a 30-day chart |
| **Settings** | Your assumptions, such as tax, order slots and Quick Forge, and your watched items. Edit the yellow cells |
| **Market** | One row per Bazaar product with every figure above. A clean table to give an AI for one-off questions |
| **History** | Daily median offer and order per product over the history window |
| **Recipes** | Every Forge and crafting recipe from NEU, one row per input, with Bazaar prices for inputs and outputs |
| **About** | What every column on the data tabs means |

**The lists on Flip, Make and Today:**
- Every list has the same columns: action, the strategy's ranking measure, profit, capital, best-case time, flow, competition, break-even drop, warnings and a one-line reason. Detail columns follow, grouped and collapsed: click **+** above the column letters to show them.
- Prices assume buy orders and sell offers at #1, after tax. Every time is a best case for someone holding #1.
- There is no assumed share of the market. The flow and competition columns show how much there is to share.
- Today shows the top rows whose prices aren't in doubt. A spike, a thin top or an empty side keeps a row on the Flip or Make tab only, and Today says how many.
- **Green rows** have an unusually wide spread in a busy market (above 50% by default). Such gaps come from sudden moves or impatient traders and can be worth acting on. They stay on Today, shaded, because they may close quickly.
- Until daily runs have built a week of history, most rows warn that a spike can't be ruled out. Watched items have history from the start.
- Crystals count as free. Book combining stops at level V. It leaves out enchantments that level up through use, and levels whose anvil cost jumps from the level below, which usually means they only drop. The anvil's experience cost isn't counted.

**Settings:**
- `update` keeps the Settings tab exactly as you left it.
- A value that doesn't make sense, such as text where a number belongs, stays as you typed it. The default is used until you fix it, and Today says so.
- **Watched items** get about 35 days of 5-minute history from Skytrack. Competition and risk figures need that history. Each item adds about a second to `update`. The list starts with Flawless and Perfect Jade, Sapphire, Amber, Amethyst, Topaz and Ruby.

**Item tab:**
- Names must match the Market tab. Capitals don't matter.
- The best-case times assume you hold #1 and take every instant trade on your side. They are lower bounds.
- For an exact fill price at your quantity, use `check`.

Times on Today are your computer's local time. History days are UTC days.

## Commands

| Command | What it does |
|---|---|
| `skyblock update` | Fetch, rebuild the workbook and open it |
| `skyblock check ITEM [-q N] [--offline]` | The full picture for one item at live prices, using the workbook's Settings |
| `skyblock collect [--skytrack IDS] [--force]` | Fetch and store data without building the workbook |
| `skyblock status` | What the database holds |

Put the global `--db PATH` before the command to use another database.

Each fetch handles every source separately, so one failure doesn't stop the rest:

| Source | Fetched | Stored |
|---|---|---|
| Hypixel Bazaar | Every run | Per-product summary of each snapshot, kept permanently: best ask and bid, units and orders at the top, within 1% and within 5%, side totals and 7-day volumes. Full depth (up to 30 levels per side) for the last 7 days |
| Hypixel election | Every run | Mayor, minister, perks and any election in progress |
| Hypixel items | When older than 20 hours | Names, tiers and NPC sell prices |
| NEU recipes | Checked when older than 20 hours. Downloaded (about 23 MB) only when the repository changed | Forge recipes with base durations, and crafting recipes, with IDs converted to Hypixel's form (`INK_SACK-3` becomes `INK_SACK:3`) |
| Skytrack | Watched items, items you `check`, and items named with `--skytrack`, when older than 20 hours | About 35 days of 5-minute ask and bid quotes |

`check` accepts a product ID or a name, in full or in part. It prints:
- Prices: buy-now and sell-now costs for your quantity, and the flip at the #1 spots after tax.
- Market: trades per hour, best-case fill times while holding #1, competition near the top, and how often the top prices change.
- History: 3-day and 7-day levels and the usual daily move.
- Risk: the price fall that erases the profit and how often that happened, the exit floor including the NPC sell price, and the item's Forge time with Quick Forge and the current mayor.
- Warnings: price spikes or dips, thin listings at the top of the book, missing history, and order-size limits.

Live prices from `check` aren't stored, but the item's Skytrack history is fetched once its stored copy is 20 hours old.

`update` exits with an error when the Bazaar, mayor, items or recipes couldn't be fetched, and still builds the workbook from stored data. Skytrack problems only show on Today, because an item Skytrack doesn't track would otherwise stop the launcher every day. `collect` exits with an error only when it couldn't get fresh Bazaar prices. The schema and its conventions are documented in `skyblock/store.py`. In this project, *ask* is the lowest sell offer and *bid* is the highest buy order.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests
```

The tests run offline against saved API responses in `tests/fixtures`, using a fake network. They cover the parsers, storage, collector, calculations, settings, workbook and command line, plus version 1's snapshot storage and statistics. To refresh the fixtures from the live APIs, run `.venv/bin/python tests/make_fixtures.py`. Tests that check specific values may need updating afterwards.

## Version 1

Version 1 (`bazaar.py`, `session_plan.py` and `bazaar.sqlite3`) still works until phase 4 of the plan replaces it. Its hand-built workbooks in `outputs/first-market-workbook` are retired and kept only as a layout reference.

### Commands

```sh
.venv/bin/python bazaar.py collect
.venv/bin/python bazaar.py rank --budget 5000000
.venv/bin/python bazaar.py rank --budget 5000000 --live --allow-short-history
```

`collect` saves the latest Hypixel snapshot for its UTC date. Rerunning it with an older or identical snapshot leaves the stored data intact. Use `collect --input snapshot.json` to import a saved Hypixel API response. `rank --live` uses current quotes for the ranking without writing them to daily history. Use the global `--db PATH` before the subcommand to select another database.

Rankings are CSV on standard output, with status and snapshot age on standard error. In a single-flip ranking, the budget applies to each candidate individually. Adjust the defaults with `--tax-pct`, `--max-daily-share-pct`, and `--max-entry-premium-pct`.

### How the ranking works

- The buy-order price improves the best bid by 0.1 coins. The sell-offer price undercuts the best ask by 0.1 coins. Estimated profit assumes both orders fill at those prices and deducts the configured sales tax.
- Position size is capped by the budget and by 1% of the slower side’s rolling seven-day activity divided by seven. This is a sizing heuristic. It does not predict fill time.
- The default screen uses seven prior UTC days with both quotes available. Entry can be at most 5% above the mean instant-sell quote, and the trade must still be profitable after tax if the exit falls to the mean instant-buy quote. `--allow-short-history` uses whatever paired history is available and reports the number of days in each row. With zero days, the price screen uses only the current book.

### Planning flips for a session

```sh
.venv/bin/python bazaar.py rank --budget 40000000 --session-minutes 240 --check-minutes 30 --order-slots 4 --max-actions 18
```

In session mode, `--budget` is one shared bankroll. The planner tests batch sizes, then reserves part of the bankroll for each selected item. Each position can run alongside the others and reuse its own coins after a sale. The planner compares allocations based on total profit and profit per coin, and reports the best single-item position under the same constraints. Use repeatable `--item PRODUCT_ID` options to compare a shortlist. A live refresh still fetches the whole Bazaar in one request.

The model uses separate hourly flow estimates for instant sells into your buy order and instant buys from your sell offer. Set `--fill-share-pct 20` to test an actively managed scenario on both sides. Add `--buy-fill-share-pct 50` to model priority sourcing while keeping resale at 20%. `--sell-fill-share-pct` overrides the sell side. The default assumption is 1% on each side unless you change it. `--max-daily-share-pct` controls the separate position-size cap, so changing a fill assumption alone can still leave the batch constrained at the default cap.

The slow scenario uses `--slow-fill-pct` of each assumed rate (50% by default). Each phase advances at a scheduled check. A round trip budgets three management steps: placing the buy order, claiming items and listing them, and claiming the proceeds. `--plan-for slow` sizes batches for slower fills. The CSV reports buy and sell times separately and modeled profit from completed cycles under the same planned repeat counts.

These are fill scenarios at the quoted prices. The initial planner keeps each position's bankroll reserved for the session, uses a heuristic allocation, and leaves repricing, game order limits, and inventory handling for future iterations. The CSV shows reserved coins and the capital that could still be tied up in a partial cycle under slow fills.

For a one-position priority-buy example, run the session planner against the saved quotes:

```sh
.venv/bin/python bazaar.py rank --budget 65000000 --session-minutes 240 \
  --check-minutes 1 --max-actions 3 --max-daily-share-pct 10 \
  --fill-share-pct 20 --buy-fill-share-pct 50 --allow-short-history \
  --item DIVAN_POWDER_COATING
```

The planned **patient-flip** view would cover high-value, low-volume positions held beyond a session. The current session planner requires at least one full buy-and-sell cycle to fit its horizon at the assumed fill rate. Estimating coins per active minute for patient orders still needs a journal of actual fills, checks, reprices, and canceled or expired orders.

### Item price history and volatility

```sh
.venv/bin/python bazaar.py history ENCHANTED_DIAMOND
.venv/bin/python bazaar.py history ENCHANTED_DIAMOND --source skytrack --days 30 --move-pct 8
```

The local history uses each day's saved quote. The optional [Skytrack source](https://skytrack.twango.dev/docs) uses the median of each completed UTC day's recent intraday quotes and reports the sampled midpoint range within each day. The Skytrack query leaves the local database intact.

The CSV shows day-to-day percentage changes in both the midpoint and the instant-sell quote. The summary reports the sample standard deviation of daily changes and the number of moves at or above the selected threshold in either direction. A day's midpoint is based on quotes that had both sides available. Days with a missing quote or a gap in dates break the daily comparison. These metrics describe quoted prices. A thin or shifting order book can move quotes with little trading activity.

For shorter timescales, the `intraday` command counts how often prices change by a chosen percentage over 5-, 15-, 30-, or 60-minute intervals:

```sh
.venv/bin/python bazaar.py intraday ENCHANTED_DIAMOND --minutes 15 --days 7 --move-pct 2
```

The command uses recent Skytrack quotes and reports the share of comparable intervals that meet the threshold, the counts of rises and drops, and the median absolute move. It compares the last valid quote in consecutive UTC intervals and skips intervals without a comparable pair. The summary reports coverage, which matters when using intervals as short as the source's sampling cadence. The CSV includes the actual elapsed time between the compared quotes. A move that reverses between the selected quotes can go uncounted. No prices are written to the local database.

### Database

The `bazaar_daily` table is keyed by `day_utc` and `product_id`. It stores Hypixel’s timestamp, the best instant-buy and instant-sell quotes and their visible quantities, and the rolling seven-day activity on each side. Missing quotes are SQL `NULL` with zero quantity. The weekly volume fields are overlapping windows, so use the latest value for each side instead of summing them across days.

```sql
SELECT day_utc, instant_buy_price, instant_sell_price,
       instant_buy_volume_7d, instant_sell_volume_7d
FROM bazaar_daily
WHERE product_id = 'FLAWLESS_RUBY_GEM'
ORDER BY day_utc DESC;
```

### Inventory and handling constraints

Future flip, crafting, and Forge analyses should account for inventory handling at each step where the player moves items. The effective batch size depends on the item's stack size, the player's free inventory slots and available sack capacity, and whether the action can use the sack directly. Use that batch size to estimate manual transfers and active handling time alongside coin cost and market wait. A route that exceeds the player's handling budget can then be excluded even if its Bazaar prices look cheaper.

Gemstone sourcing is a first example. Compare how many batches each tier requires when buying or claiming from the Bazaar and when supplying the crafting steps for a Forge recipe.
