# SkyBlock Bazaar assistant

A tool for deciding what to trade on the Hypixel SkyBlock Bazaar. A job on GitHub collects prices and recipes four times a day, keeps the price history, and publishes a password-protected website to read before playing (see [On GitHub](#on-github)). The same figures download as a workbook. It only gives advice and never acts in the game. The design and build order are in [PLAN.md](PLAN.md).

## Daily use

1. **Before playing:** open the website and read Today. A banner warns when the prices are more than 8 hours old.
2. **Before placing an order:** click **Refresh prices**, then look the item up on the Item page with your quantity.

Nothing needs to run on your own computer. Setup and Running locally below are only for development.

## Setup

Only needed to run the commands locally. Everything installs into a virtual environment inside the project folder. Nothing goes into the global Python. The third-party packages are `openpyxl`, for writing the workbook, and `cryptography`, for the encrypted database and website.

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

Git ignores the environment, the databases and `outputs/`. The job on GitHub holds the real database. To work with a copy, see "To work with the database locally" under [On GitHub](#on-github).

## Running locally

`.venv/bin/skyblock update` (`.venv\Scripts\skyblock.exe update` on Windows) fetches prices into the local database, rebuilds `outputs/Skyblock.xlsx` and opens it. The previous workbook is kept as `Skyblock (previous).xlsx`. `update` reads your Settings from the saved workbook before rebuilding it. If the workbook is open in LibreOffice, `update` stops and asks you to save and close it. Unsaved edits can't be read. The local database doesn't get the job's runs, so its history falls behind the website's.

`check` gives the full picture for one item at live prices, for example `.venv/bin/skyblock check perfect ruby -q 7`.

`update` options:
- `--offline` rebuilds from stored data without any network requests.
- `--no-open` doesn't open the workbook afterwards.
- `--force` refetches items, recipes and history even if they are fresh.
- `--workbook PATH` builds a different file.

## The workbook

The workbook is the website's **Workbook** download; a local `update` builds the same file. It is built for LibreOffice Calc and also opens in Google Sheets and Excel. Every figure is calculated in Python and written as a value. The only formulas are lookups on the Item tab.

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
- Every list has the same columns: action, the strategy's ranking measure, profit, capital, best-case time, flow, **vs 7-day** (today's price against its 7-day level; for Forge and crafts, the output's), break-even drop, warnings and a one-line reason. A high vs 7-day means the price may be peaking. Detail columns follow, grouped and collapsed: click **+** above the column letters to show them.
- Prices assume buy orders and sell offers at #1, after tax. Every time is a best case for someone holding #1.
- Crafting and book-combining rows also show **Inputs bought now** and **Profit if bought now**: the inputs taken at once from the lowest sell offers up, for example all 16 level I books. These read n/a when the visible sell offers hold too few.
- On the website, the Forge list's second column is **Forge time**, with Quick Forge as set and the current mayor. In the workbook it is the "Forge hours" detail column.
- There is no assumed share of the market. The flow column shows how much there is to share. Competition (rival orders within 1% of the top) is at the end of the detail columns.
- Today shows the top rows whose prices aren't in doubt. A spike, a thin top or an empty side keeps a row on the Flip or Make tab only, and Today says how many.
- **Green rows** have an unusually wide spread in a busy market (above 50% by default). Such gaps come from sudden moves or impatient traders and can be worth acting on. They stay on Today, shaded, because they may close quickly.
- Until daily runs have built a week of history, most rows warn that a spike can't be ruled out. Watched items have history from the start.
- Crystals count as free. Book combining stops at level V. It leaves out enchantments that level up through use, and levels whose anvil cost jumps from the level below, which usually means they only drop. The anvil's experience cost isn't counted.

**Settings:**
- The website and its workbook download use `settings.toml` in the repository. Edits on the Settings tab only take effect for a local `update`.
- `update` keeps the Settings tab exactly as you left it.
- A value that doesn't make sense, such as text where a number belongs, stays as you typed it. The default is used until you fix it, and Today says so.
- **Watched items** get about 35 days of 5-minute history from Skytrack. Competition and risk figures need that history. Each item adds about a second to `update`. The list starts with Flawless and Perfect Jade, Sapphire, Amber, Amethyst, Topaz and Ruby.

**Item tab:**
- Names must match the Market tab. Capitals don't matter.
- The best-case times assume you hold #1 and take every instant trade on your side. They are lower bounds.
- For the cost of buying your quantity now, use the website's Item page after **Refresh prices**. Locally, `check` gives the same.

Times on Today are your computer's local time. History days are UTC days.

## Commands

| Command | What it does |
|---|---|
| `skyblock update` | Fetch, rebuild the workbook and open it |
| `skyblock check ITEM [-q N] [--offline]` | The full picture for one item at live prices, using the workbook's Settings |
| `skyblock collect [--skytrack IDS] [--settings FILE] [--force]` | Fetch and store data without building the workbook. `--settings` also fetches history for the file's watched items |
| `skyblock status` | What the database holds |
| `skyblock vault pack FILE` / `vault unpack FILE` | Encrypt the database into FILE, or decrypt FILE into the database, with the key in `DB_KEY` |
| `skyblock heartbeat [README.md]` | Update the README's weekly heartbeat line |
| `skyblock site FOLDER [--settings FILE]` | Build the encrypted website into FOLDER, with the password in `SITE_PASSWORD` |

Put the global `--db PATH` before the command to use another database.

Each fetch handles every source separately, so one failure doesn't stop the rest:

| Source | Fetched | Stored |
|---|---|---|
| Hypixel Bazaar | Every run | Per-product summary of each snapshot, kept permanently: best ask and bid, units and orders at the top, within 1% and within 5%, side totals and 7-day volumes. Full depth (up to 30 levels per side) for the last 14 days |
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

`update` exits with an error when the Bazaar, mayor, items or recipes couldn't be fetched, and still builds the workbook from stored data. Skytrack problems only show on Today, because an item Skytrack doesn't track would otherwise make every update fail. `collect` exits with an error only when it couldn't get fresh Bazaar prices. The schema and its conventions are documented in `skyblock/store.py`. In this project, *ask* is the lowest sell offer and *bid* is the highest buy order.

## On GitHub

A scheduled job (`.github/workflows/collect.yml`) collects prices four times a day: at 02:17, 08:17, 14:17 and 20:17 UTC. Each run:

1. Installs the package and runs the tests. A failing test stops the run before the database is touched.
2. Downloads the newest database from the `database` release and decrypts it.
3. Runs `skyblock collect --settings settings.toml`: Bazaar, mayor, items and recipes as usual, plus Skytrack history for the watched items once a day.
4. Encrypts the database again, uploads it as a new file and then removes all but the newest three.
5. Builds the website from the new data and publishes it on GitHub Pages.
6. Once a week, updates the heartbeat line at the end of this README and commits it, because GitHub switches off scheduled jobs in a public repository after 60 days without activity.

A run that fails before step 4 saves nothing. One that fails at the website keeps the new data, and the previous site stays up. Either way GitHub emails the repository owner. To start a run by hand, open the **Actions** tab, choose **Collect prices** and click **Run workflow**.

- **`settings.toml`** holds the watched items and any setting that differs from the defaults, using the workbook's keys.
- **The database files** on the release are compressed and encrypted with AES-256-GCM using the `DB_KEY` secret. Without the key they can't be read. Full order books are kept for 14 days, and everything else for good.
- **The website** is at the repository's GitHub Pages address (Settings → Pages). It asks for the `SITE_PASSWORD` password, and can remember it on that computer until you click **Lock**. Its pages mirror the workbook: Today, Flip, Make, Item (any product, with a 30-day chart), Market, History and About. **Workbook** downloads the same figures as an .xlsx file. A banner warns when the prices are more than 8 hours old. It is laid out for a desktop screen.
- **Capital and Quick Forge** sit in the bar under the header and are saved in that browser only. Type your capital as players write it (`1.5b`, `250m`, `40k`). Rows that need more than it are left out: one unit for a flip, one craft, or one Forge job. Hourly profit capacities are scaled down, shown in italics, when an hour of trading costs more than your capital, and Forge rows say how many of your jobs it covers. The Quick Forge switch shows every Forge figure with your `quick_forge` setting or without it. The workbook download always uses `settings.toml` as it is.
- **Refresh prices** in the header fetches the Bazaar straight from Hypixel (about 0.5 MB) and recalculates the flips, on Flip and Today, and the Market and Item figures with it. Figures that need history stay from the latest run: the 3-day and 7-day levels, the usual daily move, change rates and Skytrack. So do the Forge and craft lists. The status line says which prices are live. With the live order book, the Item page also shows the cost of buying your quantity now from the sell offers. The button rests 20 seconds after a refresh, and reloading the page goes back to the run's prices.
- **What is public:** the page code in `skyblock/web`, like the rest of the repository. Every figure is in `data.bin` and the workbook in `workbook.bin`, both encrypted with AES-256-GCM under a key derived from the password (PBKDF2-SHA256, 600,000 rounds). Without the password they can't be read.
- **To build the site locally,** run `SITE_PASSWORD=<the password> .venv/bin/skyblock --db copy.sqlite3 site site`, then serve the `site` folder, for example with `.venv/bin/python -m http.server --directory site`. Opening `index.html` as a file doesn't work, because browsers block the data download from a file.
- **To work with the database locally,** download the newest file from the release, then run `DB_KEY=<the key> .venv/bin/skyblock --db copy.sqlite3 vault unpack skyblock-<time>.sqlite3.enc`. Don't upload a local database over the job's copy unless the job is switched off, or the two histories fork.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests
```

The tests run offline against saved API responses in `tests/fixtures`, using a fake network. They cover the parsers, storage, collector, calculations, settings, strategies, workbook, website and command line. The website's JavaScript tests in `tests/js` need Node.js 20 or later; `tests/test_website.py` runs them against a site it builds, and skips them if Node isn't installed. To run them alone: `node --test tests/js/*.test.mjs` (the page tests skip without a built site). The live refresh repeats the flip calculations in `skyblock/web/live.js`. Python and JavaScript both work through the shared cases in `tests/fixtures/live_cases.json`, and every figure and sentence must match, so a change to the flip or price rules has to be made in both. To refresh the fixtures from the live APIs, run `.venv/bin/python tests/make_fixtures.py`. Tests that check specific values may need updating afterwards.

## Version 1

Version 1 (`bazaar.py` and `session_plan.py`) was retired on 2026-12-17. Its code is in git history up to commit `9580e38`. Its database is kept, outside git, as `outputs/v1/bazaar.sqlite3`. Its one snapshot from 2026-12-14 was copied into `skyblock.sqlite3` as Hypixel price history. Its hand-built workbooks in `outputs/first-market-workbook` are kept only as a layout reference.

Collector heartbeat (updated weekly by the scheduled job): 2026-12-22
