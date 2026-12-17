# SkyBlock Bazaar tracker

This local tracker saves one row per Bazaar product per UTC day in `bazaar.sqlite3`. Each collection uses one request for the full Bazaar.

## Excel workbook

Open [SkyBlock Bazaar and Forge – Settings](outputs/first-market-workbook/SkyBlock%20Bazaar%20and%20Forge%20-%20Settings.xlsx). The workbook opens on **Settings**, where all yellow inputs are grouped. Use that tab to change the sales tax, Forge reduction and idle time, gemstone batch and handling limits, timed buy orders, and flip assumptions.

| Tab | What it shows |
|---|---|
| **Forge** | Eleven Bazaar-priced recipes and six Perfect gemstones compared by after-tax coins per Forge-slot hour. Compare instant trades, buy orders paired with sell offers, or instant purchases followed by sell offers. Perfect gemstones also show the rate at the three-day average resale price. Check the listed unlocks. Slot hours include the idle allowance and exclude Bazaar wait and hands-on crafting time. |
| **Gemstones** | Jade, Sapphire, Amber, Amethyst, Topaz, and Ruby as a reference. Compare the four material tiers using visible order-book depth, estimated wait, and manual batch limits. Enter a timed purchase on Settings to calibrate a tier's wait to your own pace. The required crystal is assumed available for each Forge job. Resale shows the snapshot price and the average from the previous three completed UTC days. |
| **Flip Plan** | A saved four-hour portfolio, a book-combining benchmark with separate hands-on and elapsed times, and editable fill scenarios for Divan’s Powder Coating and End Stone Idol. The scenarios start at 20% buy and 20% sell for active trading, and 50% buy and 20% sell for priority sourcing. |

The workbook recalculates settings against embedded data from **December 14, 2026**. **Market** shows the quote timestamp and the source data. The four-hour portfolio is a saved example. Use the CLI to recalculate a session allocation from fresh quotes. The project currently exports CSV from the CLI, and the full workbook was assembled separately.

## Local environment

The project is being rebuilt according to [PLAN.md](PLAN.md). The commands below are version 1 and keep working until each part is replaced.

`pyproject.toml` declares Python 3.11 or newer and the third-party packages, currently only `openpyxl` for writing spreadsheets. Everything installs into a virtual environment inside the checkout. Nothing goes into the global Python.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python bazaar.py collect
.venv/bin/python bazaar.py rank --budget 5000000
.venv/bin/python bazaar.py rank --budget 5000000 --live --allow-short-history
```

On Windows, create the environment with `py -3 -m venv .venv` and run the commands with `.\.venv\Scripts\python.exe`.

Create a fresh environment after cloning the private repository on another computer. Git ignores the virtual environment and local database. To bring the saved history with you, copy `bazaar.sqlite3` into the new checkout after collection finishes.

`collect` runs on demand and saves the latest Hypixel snapshot for its UTC date. Rerunning it with an older or identical snapshot leaves the stored data intact. Use `collect --input snapshot.json` to import a saved Hypixel API response. `rank --live` uses current quotes for the ranking without writing them to daily history. Use the global `--db PATH` before the subcommand to select another database.

Rankings are CSV on standard output, with status and snapshot age on standard error. Redirect the CSV to a file when you want to open it in Excel. In a single-flip ranking, the budget applies to each candidate individually. Adjust the defaults with `--tax-pct`, `--max-daily-share-pct`, and `--max-entry-premium-pct`.

## Version 2 data collection

Version 2 lives in the `skyblock` package and writes to `skyblock.sqlite3`. The version 1 commands and `bazaar.sqlite3` are untouched.

```sh
.venv/bin/skyblock collect
.venv/bin/skyblock collect --skytrack PERFECT_RUBY_GEM DIVAN_POWDER_COATING
.venv/bin/skyblock status
```

On Windows the command is `.venv\Scripts\skyblock.exe`.

Each `collect` run takes a few seconds and handles each source separately, so one failure doesn't stop the rest:

| Source | Fetched | Stored |
|---|---|---|
| Hypixel Bazaar | Every run | Per-product summary of each snapshot, kept permanently: best ask and bid, units and orders at the top, within 1% and within 5%, side totals and 7-day volumes. Full depth (up to 30 levels per side) for the last 7 days |
| Hypixel election | Every run | Mayor, minister, perks and any election in progress |
| Hypixel items | When older than 20 hours | Names, tiers and NPC sell prices |
| NEU recipes | Checked when older than 20 hours. Downloaded (about 23 MB) only when the repository changed | Forge recipes with base durations, and crafting recipes, with IDs converted to Hypixel's form (`INK_SACK-3` becomes `INK_SACK:3`) |
| Skytrack | Only for items named with `--skytrack`, when older than 20 hours | About 35 days of 5-minute ask and bid quotes |

Before placing an order, check one item against live prices:

```sh
.venv/bin/skyblock check perfect ruby -q 7
.venv/bin/skyblock check DIVAN_POWDER_COATING --offline
```

`check` accepts a product ID or a name, in full or in part. It prints:
- Prices: buy-now and sell-now costs for your quantity, and the flip at the #1 spots after tax.
- Market: trades per hour, best-case fill times while holding #1, competition near the top, and how often the top prices change.
- History: 3-day and 7-day levels and the usual daily move.
- Risk: the price fall that erases the profit and how often that happened, the exit floor including the NPC sell price, and the item's Forge time with Quick Forge and the current mayor.
- Warnings: price spikes or dips, thin listings at the top of the book, missing history, and order-size limits.

Live prices from `check` aren't stored, but the item's Skytrack history is fetched once its stored copy is 20 hours old. The assumptions, such as your 1.125% tax, 21 order slots and 30% Quick Forge, are defaults in `skyblock/settings.py` until the workbook's Settings tab exists.

`--force` refetches everything. `collect` exits with an error only when it couldn't get fresh Bazaar prices. The schema and its conventions are documented in `skyblock/store.py`. In this project, *ask* is the lowest sell offer and *bid* is the highest buy order.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests
```

The tests run offline against saved API responses in `tests/fixtures`, using a fake network for the collector. They cover version 1's snapshot storage and statistics, and version 2's parsers, storage, collector and command line. To refresh the fixtures from the live APIs, run `.venv/bin/python tests/make_fixtures.py`. Tests that check specific values may need updating afterwards.

## How the ranking works

- The buy-order price improves the best bid by 0.1 coins. The sell-offer price undercuts the best ask by 0.1 coins. Estimated profit assumes both orders fill at those prices and deducts the configured sales tax.
- Position size is capped by the budget and by 1% of the slower side’s rolling seven-day activity divided by seven. This is a sizing heuristic. It does not predict fill time.
- The default screen uses seven prior UTC days with both quotes available. Entry can be at most 5% above the mean instant-sell quote, and the trade must still be profitable after tax if the exit falls to the mean instant-buy quote. `--allow-short-history` uses whatever paired history is available and reports the number of days in each row. With zero days, the price screen uses only the current book.

## Planning flips for a session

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

## Item price history and volatility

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

## Database

The `bazaar_daily` table is keyed by `day_utc` and `product_id`. It stores Hypixel’s timestamp, the best instant-buy and instant-sell quotes and their visible quantities, and the rolling seven-day activity on each side. Missing quotes are SQL `NULL` with zero quantity. The weekly volume fields are overlapping windows, so use the latest value for each side instead of summing them across days.

```sql
SELECT day_utc, instant_buy_price, instant_sell_price,
       instant_buy_volume_7d, instant_sell_volume_7d
FROM bazaar_daily
WHERE product_id = 'FLAWLESS_RUBY_GEM'
ORDER BY day_utc DESC;
```

## Inventory and handling constraints

Future flip, crafting, and Forge analyses should account for inventory handling at each step where the player moves items. The effective batch size depends on the item's stack size, the player's free inventory slots and available sack capacity, and whether the action can use the sack directly. Use that batch size to estimate manual transfers and active handling time alongside coin cost and market wait. A route that exceeds the player's handling budget can then be excluded even if its Bazaar prices look cheaper.

Gemstone sourcing is a first example. Compare how many batches each tier requires when buying or claiming from the Bazaar and when supplying the crafting steps for a Forge recipe.
