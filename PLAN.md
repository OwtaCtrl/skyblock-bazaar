# Plan: SkyBlock trading assistant, version 2

Status: agreed 2026-12-17. Phases 0 to 4 are built, and version 1 is retired. Phase 5, agreed 2026-12-22, moves collection to GitHub and replaces the workbook with a private website; its steps 1 to 4 are built. Where sections 2, 5 and 12 describe the workbook routine, phase 5 in section 11 takes precedence.

## 1. Why a plan

Version 1 started as a flip screener, and features were then added one fix at a time. That left three problems:

- Calculations are split between Python and formulas in a workbook built by hand.
- The same assumptions are written in both places.
- The workbook can't be rebuilt from the database, and the checks that were run were never saved as tests.

This plan sets the target first, so each later feature fits into one structure instead of being attached to whatever exists.

## 2. The user and the routine

- More than 1b coins, so **capital is rarely the limit**. The limits are attention, order slots, Forge slots and how much each market can absorb.
- Bazaar Flipper is at the free maximum: **1.125% tax** and **21 order slots** (14 base + 7). The paid level, for 100 gems, would add another +7 slots and −0.125% tax.
- Trades by hand, at home, using mods that alert on undercuts and overbids. When active, **holds the #1 spot most of the time**, minus the mod's reaction delay.
- Mines and uses the Forge, mainly with the five main gems: Jade, Sapphire, Amber, Amethyst and Topaz. Crystals are always on hand. HotM Quick Forge cuts Forge time by **30%**.
- Benchmark to beat: combining 16 level I books into a level V for about 2–2.5m with little effort.
- Plays on a Windows PC **without Excel**. The workbook is opened in **LibreOffice Calc**.
- **Decisions:**
  - One workbook, built by one command run about once a day before playing.
  - Assume every recipe is unlocked.
  - Crystals cost nothing in Forge calculations, because they are always on hand.
  - No trade logging.
  - Show the market's volumes and competition instead of assuming what share of the market you capture.

The routine the tool should support:

1. **Before playing:** double-click one launcher. It fetches prices, rebuilds the workbook and opens it. Pick a few actions.
2. **While playing:** before placing an order, check one item against live prices.

The tool only gives advice. It never acts in the game.

## 3. What a trader needs to decide

| Question | What answers it |
|---|---|
| What is worth doing today? | Short ranked lists for flips and for crafting, with matching columns |
| Is this price real? | A price that resists thin or fake listings, compared with the 3-day and 7-day baselines and flagged for spikes |
| How fast does this market move? | Units per hour on each side, and the time to fill your size if you held #1 throughout |
| How contested is it? | The number of orders near the top and how often the top price changes |
| What can go wrong, and how badly? | The price move that would erase the profit, how often moves that large happen, and the worst-case exit value |
| What is changing in the game? | Current mayor and minister and their perks, election timing, and how fresh the data is |

## 4. Show the market and let the trader judge

Version 1 estimated how long a trade would take by assuming you capture a share of the market's trading (1%, 20% or 50%). That share can't be observed, and without a trade log it can't be calibrated either. Version 2 drops it and shows measurable facts instead:

- **Flow:** instant buys and instant sells per hour, from Hypixel's 7-day volumes.
- **Best-case time:** the time to fill your quantity if you held #1 the whole time and took all the flow on that side. The Bazaar fills the best price first, so this holds while you are on top. It is a lower bound, and it is labelled as one.
- **Contest:**
  - Orders within 1% of the best bid and best ask, from the order book.
  - How often the top price changed per hour, from intraday quotes.
  - With several active competitors who also use alert mods, the #1 spot rotates among them. The number of nearby orders is a rough guide to how many ways the flow is split.
- **Spread trend:** whether the gap between bid and ask is holding up or being competed away. In a contested market the visible spread is what's left after competition, and joining it can narrow it further.

**Rankings without assumptions:**

- **Active flips** are ranked by *hourly profit capacity*: net margin per unit × units per hour on the slower side. That is what a #1 holder could earn per hour with no competition. The contest columns next to it show how far reality may fall short.
- **Patient flips** are ranked by net profit per unit above a minimum you set, with best-case days to fill.
- **Forge and crafting** are ranked by coins per Forge-slot hour, with best-case time to buy the materials.

There is no single score across all of these. Without trade data, a combined "coins per hands-on hour" would look precise but rest on a guess. The **Today** tab shows the top few from each list instead.

Every row in every list uses the same core columns: action, net profit, capital, best-case time, flow, vs 7-day, risk, flags. (Contest was a core column until 2026-12-22, when the user moved it to the details.) That keeps them comparable by eye.

## 5. Interface

**Two actions:** (the interface up to phase 4. From phase 5 the website replaces both for daily use, and they remain for development.)

- `update`: reads your Settings from the workbook, fetches data, stores it, rebuilds the workbook and opens it. On the home PC this is a desktop shortcut that you use instead of opening the file directly. Opening the spreadsheet itself can't trigger a refresh without macros, and macros don't run in Google Sheets.
- `check ITEM [quantity]`: live quote in the terminal. Shows the current price compared with the 3-day and 7-day baselines, the depth available for that quantity, the contest picture, and a suggested maximum bid and minimum ask.

**One workbook:**

1. **Settings:** every input in one place. This tab is yours. `update` reads it first and writes it back unchanged.
2. **Today:** data freshness, mayor and perk effects, the top few rows from each list, and warnings.
3. **Flip:** active and patient flips.
4. **Make:** Forge recipes, including Perfect gemstones and the best material tier with handling cost, plus crafts such as book combining.
5. **Item:** type an item name to see its summary, depth, contest and 30-day chart.
6. **Data tabs:** Market, History and Recipes. These are clean tables to give an AI for one-off questions.

**Keeping one workbook safe:**

- Settings use a fixed layout of setting name and value, so `update` can read them back reliably.
- If the workbook is open, the spreadsheet app locks it, and unsaved edits can't be read anyway. `update` then asks you to save and close it rather than writing a second copy.
- Only use features that work the same in LibreOffice Calc, Google Sheets and Excel:
  - Plain formulas, using `INDEX`/`MATCH` rather than `XLOOKUP`.
  - Freeze panes, simple conditional formatting and simple charts.
  - No macros.
- A backup of the previous workbook is kept on every rebuild.

**Layout rules:**

- Each tab starts with the answer. Details come below it.
- At most about 8 visible columns by default. Detail columns are grouped and collapsed.
- Every row has a plain-language reason column.
- Every assumption is a visible setting.

**Trade-off already accepted:** all calculations run in tested Python, so changing a setting means re-running `update`, which takes seconds. Writing `.xlsx` files needs `openpyxl`, installed only into the project's `.venv`.

## 6. Data

| Source | What it provides | Status |
|---|---|---|
| Hypixel Bazaar (`/v2/skyblock/bazaar`, no key, one request) | 30 price levels per side with units and order counts per level, totals per side, and 7-day trading volume | Used. Order counts and depth aren't stored yet |
| Hypixel items (`/v2/resources/skyblock/items`) | Names, tiers and NPC sell price (831 of the 2,263 Bazaar products have one) | Not used. Gives an exit floor; End Stone Idol's NPC price is 1m |
| Hypixel election (`/v2/resources/skyblock/election`) | Current mayor, minister and perk text | Not used. Currently Cole (Molten Forge: −25% Forge time; Mining Fiesta: mining drops Refined Minerals and Glossy Gemstones) with minister Aatrox |
| NEU repository (`items/*.json`) | Recipes, including `type: forge` with inputs and duration in seconds, and HotM requirements | Not used. Replaces recipes typed in by hand |
| Skytrack | About 34 days of intraday quotes per item, one request per item | Used for history and intraday stats. Also the source for how often the top price changes |

**Storage: SQLite**

- A snapshot table with one row per fetch.
- A quotes table with one row per item per snapshot: best prices, depth within 1% and 5%, order counts and weekly volumes.
- A daily table with one row per item per day: median, minimum and maximum, and the number of samples.
- Static tables for items and recipes.
- A daily record of the mayor.

Several snapshots a day are allowed, but the normal pattern is one per day when you run `update`. Skytrack fills the history for days you don't play. Raw rows can be compacted into daily rows after about 30 days.

Hypixel data alone must be enough to run. Third-party sources only improve the results.

## 7. Calculations

Each of these is a small, tested function:

- **Robust price:** the average price to fill the intended quantity, walking down the book. Tiny listings far from the next price level are ignored.
- **Baselines:** 3-day and 7-day medians of daily medians, for bids and asks, with the number of days used.
- **Spike or dip:** today against the baseline, measured relative to the item's own typical daily volatility.
- **Flow and best-case time:**
  - Hourly flow = 7-day volume ÷ 168 for each side.
  - Best-case time = your quantity ÷ hourly flow.
  - Activity varies by time of day, and the weekly figure hides that.
- **Contest:**
  - Orders and units within 1% of the top price on each side.
  - How often the top price changed per hour. Skytrack samples every few minutes, so faster undercut wars are undercounted. Treat this as a lower bound.
- **Risk:**
  - The price move that erases the profit.
  - How often a move that large happened within the best-case holding time, from intraday data.
  - The exit floor: the larger of the instant-sell value for your quantity and the NPC sell price.
- **Confidence:** data age, days of history and how thin the book is.
- **Forge time:**
  - Base time from NEU, reduced by Quick Forge (a setting, 30% for you) and by the mayor's perk (read from the API).
  - The reductions **multiply**. Observed in game: a Perfect gemstone (20 h base) takes about 14 h with Quick Forge and about 10 h with Quick Forge and Molten Forge. The timer reads 10h 30m, which is 20 × 0.70 × 0.75. Adding the reductions would give 9h 00m.
- **Handling:**
  - Stack size, free slots and whether the item can go straight to sacks.
  - From those: the number of transfers and the minutes they take.
  - Also how many orders a quantity needs at 71,680 units per buy order. Seven Perfects from Rough gems needs 17.9M Rough, about 250 buy orders against 21 slots, so that route drops out without any price comparison.
  - Shared by all strategies.

## 8. Strategies

Each strategy is a small module that outputs rows with the shared columns:

- **Active flip:** repeated cycles within a session. Ranked by hourly profit capacity, with contest shown beside it.
- **Patient flip:**
  - One or a few units of high-value, low-volume items, held for days.
  - The maximum bid that still meets your minimum profit at a conservative exit.
  - Best-case days to fill.
- **Forge:**
  - Every NEU Forge recipe, all assumed unlocked.
  - Of the 124 recipes in NEU, about 42 can be priced from the Bazaar once crystals count as free. The rest produce, or need, items that trade on the Auction House or can't be traded at all, such as Divan's armour, drills, gauntlets, pets and travel scrolls. These are listed as "not priced: Auction House" so they stay visible.
  - Auction House items are out of scope, by your decision.
  - Ranked by coins per Forge-slot hour.
  - Picks the material route, including the gemstone tier and handling cost.
- **Craft:** book combining and other NEU crafting recipes. This turns your benchmark into a ranked strategy.

## 9. What we give up without a trade log

- Elapsed and hands-on time stay best-case figures. They are never estimates of your own pace.
- The tool can't learn which items you actually fill well. Your judgement, guided by the contest columns, fills that role.
- If this becomes a problem later, a log can still be added without changing the structure: it would only replace best-case times with observed ones.

## 10. Pitfalls and rules

- **The top of the book can be fake.** Patch 0.20.4 allows sell offers up to 10× the item's 7-day average. On 2026-12-17 the top two v1 "flips" (+263% and +801%) rested on a few units at the best ask. Use robust prices.
- **Holding #1 costs margin.** Each overbid narrows your spread.
- **Game limits bind before capital does.** From the [Bazaar wiki page](https://hypixelskyblock.minecraft.wiki/w/Bazaar):
  - 21 order slots for you.
  - At most **1b coins in sell offers at once**. That limits how many patient high-value flips can be listed together, for example about 17 Divan's Powder Coatings at about 59m each.
  - 71,680 units per buy order.
  - Orders expire after 7 days.
  - A 15b daily limit on the value of orders placed, which the wiki flags as unconfirmed. Repricing alone rarely comes near it.

  All of these are settings with those defaults. Each list shows the slots and sell-offer value its rows would use.
- **Mayors change markets.** Mining Fiesta adds supply of Refined Minerals and Glossy Gemstones, and Molten Forge shortens Forge time. Baselines that span an election can mislead. Show the mayor, and mark mayor changes in the history.
- **Weekly volumes overlap.** Each day's value already covers a week, so never add them up across days.
- **One snapshot a day can land on a spike.** Take more samples, or use Skytrack's daily medians.
- **Use the order book, not Hypixel's summary prices.** For the median item the summary buy price equals the best sell offer, but for about 10% of items it is at least 3% higher (checked on 2026-12-17). Prices come from the price levels themselves.
- **Third-party sources can disappear.** The tool must still work, with reduced results, using only Hypixel data.

## 11. Build order

Each phase ends with something usable.

0. **Groundwork:** set up git, add a test suite with saved API responses as fixtures, and settle the open questions below. *Done 2026-12-17:*
   - `openpyxl` is installed in `.venv` and declared in `pyproject.toml`.
   - 24 offline `unittest` tests cover snapshot parsing and storage, the daily and intraday statistics, and the external data formats. They fail when the code is deliberately broken.
   - Fixtures live in `tests/fixtures`, refreshed with `tests/make_fixtures.py`.
   - Findings for phase 1:
     - NEU crafting recipes use a 3×3 grid of `ID:count` cells, and Forge inputs can include `SKYBLOCK_COIN`.
     - Some NPC sell prices look like placeholders (Slimerald: 1). Others are a real floor worth checking, such as Flawless Ruby at 1.536m.
1. **Data:** collector v2 (depth, order counts, several snapshots a day), items, election, NEU recipes and Skytrack backfill. *Done 2026-12-17:*
   - The `skyblock` package (`hypixel`, `neu`, `skytrack`, `store`, `collect`, `cli`) writes to `skyblock.sqlite3`. Run it with `skyblock collect` and `skyblock status`.
   - 64 tests, all offline.
   - A live run took about 8 seconds: 2,263 products, 5,960 items, 124 Forge and 2,760 crafting recipes, and 42 Forge recipes that can be priced from the Bazaar.
   - Decisions made while building:
     - Daily medians are calculated when needed in phase 2, not stored as a table.
     - Full depth is kept for 7 days. Summaries are kept permanently.
     - Skytrack history is fetched only for named items. Phase 3's Settings will hold that list.
     - NEU's older top-level recipe grids (1,874 items) are read along with the `recipes` list.
2. **Calculations:** the functions in section 7, with tests. *Done 2026-12-17:*
   - Modules: `book` (walking the book, ticks, realistic top), `history` (daily medians, baselines, volatility, move frequency, top-price change rate), `rules` (tax, break-even, Forge time, order and inventory limits, exit floor), `market` (data loading, item lookup by name), `profile` (everything for one item and quantity), `settings` (defaults until phase 3).
   - `skyblock check ITEM -q N` is the usable result. Live prices aren't stored.
   - 110 offline tests. Eight deliberately injected bugs were all caught.
   - Decisions made while building:
     - Flip prices use the actual top of the book, which is conservative. The "realistic" top, after about 10 minutes of trading, only feeds the thin-top warning, and that warning needs more than one 0.1-coin price step.
     - Intraday windows end at the sample nearest their target time, within 2.5 minutes. Skytrack's spacing is 300 seconds, give or take about 20.
     - The exit floor is the larger of the after-tax value of the visible buy orders and the NPC price for the whole quantity. Both are lower bounds.
3. **Workbook skeleton:** Settings with read-back, Today, Item and the Data tabs. Retire the hand-built workbooks, keeping them only as a layout reference. *Done 2026-12-17:*
   - `skyblock update`, or `update.bat` on Windows, does the following in order:
     - Reads the Settings and the Item tab's inputs from the saved workbook.
     - Fetches the data, then the 5-minute history for the watched items.
     - Rebuilds `outputs/Skyblock.xlsx`, keeping the old copy as `Skyblock (previous).xlsx`, and opens it.
     - A live run took 12 seconds, of which building the workbook took about 2.
   - Tabs: Today, Item, Settings, Market, History, Recipes and About.
     - Today comes first, so the workbook opens on the answer. Flip and Make will go after Item.
     - About explains every data column, for people and for an AI.
   - Only the Item tab has formulas: `INDEX`, `MATCH`, `IFERROR`, `ROUNDUP` and `NA`.
     - A formula evaluator gave the same values as Python for a name, an ID, an unknown name and an item without history.
     - The workbook hasn't been opened in LibreOffice yet. That check is for the Windows PC: the chart, especially gaps for days without data, and number formats.
   - 133 offline tests. Twelve deliberately injected bugs were all caught.
   - Decisions made while building:
     - A Settings value that doesn't check out stays on the tab as typed. The default is used, and Today says so.
     - `update` refuses to write while a LibreOffice or Excel lock file exists, or while Windows holds the file. It also refuses to overwrite a workbook it can't read.
     - **Watched items** on Settings replace `--skytrack` for daily use. The default list is Flawless and Perfect Jade, Sapphire, Amber, Amethyst, Topaz and Ruby.
     - `check` reads Settings from the saved workbook.
     - Market warnings and missing-data notes are kept apart. Otherwise the Market tab would say "No 5-minute history" on about 2,200 rows.
     - `update` exits with an error only when the Bazaar, mayor, items or recipes fail. Skytrack problems show on Today, so an item Skytrack doesn't track can't stop the launcher every day.
     - Minecraft's icon glyphs are removed from the mayor's perk text.
4. **Strategies, one at a time:**
   1. Forge, the most concrete and already checked by you.
   2. Active flip.
   3. Patient flip.
   4. Craft.

   *Done 2026-12-17:*
   - `skyblock/strategies/` holds `forge`, `flip` (active and patient) and `craft`. Each returns rows with the shared columns, and `lists.py` writes them to the Flip, Make and Today tabs.
   - New settings: Forge slots (7), Forge minutes per job (5), smallest return (1%), active-flip round trip (1 hour), patient-flip minimum (1m), wide spread (50%), and rows per list and on Today.
   - 149 offline tests. Twenty-four deliberately injected bugs, 12 of them new for phase 4, were all caught. A live update took 8 seconds.
   - Decisions made while building:
     - **Material routes:** each Forge input uses the cheapest route whose buy orders fit your order slots. A route either buys the input or crafts it up through single-input recipes, such as Flawed → Fine → Flawless or Enchanted Diamond → Block. On 2026-12-17, crafting Flawed Ruby up costs 4.8m per Perfect, against 9.5m buying Flawless. Rough needs 250 buy orders and drops out, as section 7 predicted. Handling minutes are shown, not priced.
     - **Forge minutes per job** are added to Forge time. Without them, recipes that take seconds would rank absurdly high. A warning appears when your slots would make more per day than instant buyers take.
     - **Wide spread:** a flip return above 50% in a market with 10 or more trades an hour on each side is *highlighted* (green), not doubted. On 2026-12-17 Enchanted Glowstone sat at 134.7k bid against 390k ask while trading over 700 units an hour. A first version hid such rows from Today. The user corrected this: the young player base makes impulsive trades, so 50% spreads come up regularly, and they have profited from them. Show the spread and let the trader judge.
     - **Today shows only rows whose prices aren't in doubt:** spikes, thin tops and empty sides. Those rows stay on the Flip and Make tabs, and Today counts them. Highlighted rows stay on Today.
     - **Book combining** leaves out levels whose anvil experience cost (from NEU's `constants/enchants.json`, read from the same download) at least doubles from the level below. That excludes, for example, Sharpness VI, Life Steal V and Dedication IV, which otherwise showed returns of 2,000% to 3,000%. Ultimate enchantments have no cost entry, so they stay in. This is an inference from the data, not a game rule.
     - **Fallback names:** products missing from Hypixel's item list, mostly books and essences, get readable names, such as "Ultimate Legion V".
   - Still open:
     - Until about a week of daily runs exists, most items have no history, so spikes can't be detected and patient-flip exits rest on today's offer. Rows say so.
     - Neither the anvil's experience cost nor the time spent handling items is turned into coins.
   - *Version 1 retired 2026-12-17,* after the phase:
     - `bazaar.py`, `session_plan.py` and their two test files are removed. The `skyblock` package never imported them.
     - `bazaar.sqlite3` is kept, outside git, as `outputs/v1/bazaar.sqlite3`.
     - Its 2026-12-14 snapshot (1,915 products with a price) was copied into `price_samples` as Hypixel history, giving most items a quote from three days earlier. Its 2026-12-17 snapshot was not copied, because version 2 already had that day.
5. **Collection on GitHub and a private website.** *Agreed and done 2026-12-22.* Nothing runs on the user's own machines any more. GitHub collects four times a day, keeps the full database, and publishes a password-protected website that replaces the workbook for daily use.

   **Account and repository**
   - A public repository, `skyblock-bazaar`, on the user's private GitHub account. Account names and this laptop's git setup are kept in the git-ignored `LOCAL.md`, never in tracked files.
   - The existing commits carry an author name and email that must not become public. Before the first push they are rewritten to the private account's name and GitHub no-reply address. In the same rewrite, the real Skytrack test sample is replaced by made-up data in the same format, so the public repository holds none of Skytrack's data. This is safe only because nothing has been pushed yet.
   - Checked 2026-12-22 with a throwaway private repository: GitHub's job machines reach the Hypixel API, Skytrack, the GitHub API and the NEU download without being blocked.

   **The scheduled job (GitHub Actions)**
   - Runs four times a day at odd minutes, which GitHub delays less than the full hour: 02:17, 08:17, 14:17 and 20:17 UTC. It can also be started by hand. Nothing else can start it, so a stranger's pull request can never run it or reach its secrets.
   - Each run: restore the database → collect → trim old order books → check the database is intact → build the website → save the database → publish the website.
   - Runs are queued, never overlapping. A run that fails saves and publishes nothing, and GitHub emails the user.
   - Skytrack history for watched items is fetched once a day, because each request already covers about 35 days.
   - The NEU version check uses the job's own GitHub token, because GitHub limits unauthenticated requests from its shared machines.
   - Public repositories get unlimited free minutes on GitHub's standard machines. A run takes one to two minutes.
   - **Keep-alive:** GitHub switches off scheduled jobs in a public repository after 60 days without activity. The job commits one line to the README once a week with the time of the latest run. That is the only commit it ever makes.
   - Job logs are public. They show which steps ran and their status, never prices, settings or secrets.

   **The database**
   - One SQLite file, as now. It never goes into git.
   - It lives as a file attached to a GitHub release (the repository's downloads shelf). Each run downloads it, adds the new data and puts the updated copy back. The new copy is uploaded before the old one is removed, and the last three copies are kept, so a broken run can always be undone.
   - Before upload it is compressed and encrypted with a random key (`DB_KEY`). Without the key nobody can read it, even though the shelf is public. Without the key the history is also lost, so the key is backed up (see Secrets).
   - **Retention:** full order books are kept for **14 days** instead of 7, which gives the user time to decide whether to build on them. Best prices, volumes and every other table are kept for good.
   - **Size:** about 190 MB uncompressed for 14 days of order books (about 44 MB compressed), plus about 135 MB a year compressed for everything else. GitHub allows 2 GiB per release file.
   - The first run starts from the current local `skyblock.sqlite3`, which already holds Skytrack history for 17 items and the imported 2026-12-14 snapshot. After that the local copy is no longer updated.

   **The website (GitHub Pages)**
   - Built by the job after each run and published straight from the job. The pages are never committed to git.
   - The page code is public, like the rest of the repository. All data, meaning every price, list, chart and setting default, sits in encrypted files.
   - **Password:** the browser asks for it, derives the key from it with PBKDF2-SHA256 (600,000 rounds), and decrypts the data with AES-256-GCM. All of this uses the browser's built-in cryptography, so the page needs no outside libraries. The browser can remember the password on a trusted device. Search engines see only the password prompt.
   - The password is strong (five or more random words), generated for this site only and used nowhere else. With a strong password, guessing is impractical even for someone who downloads the encrypted files.
   - **Pages, mirroring the workbook:** Today, Flip, Make, Item (search any product and see its summary and chart), Market (sortable and filterable), History and About. The workbook itself is built in the same run and offered as a download behind the same password.
   - The page shows the time of the latest run, and warns when the data is more than about 8 hours old.
   - **Credits and notices:**
     - "Not affiliated with or endorsed by Hypixel", as Hypixel's API policy requires. No Hypixel branding.
     - Credit and a link for Skytrack.
     - The NEU repository's MIT copyright notice.
   - Because the site is private to the user, Skytrack's data is used and stored without asking: Skytrack publishes its data openly for use, and the only grey area was republishing it to others.

   **Settings**
   - The defaults live in a settings file in the repository and are used by every run.
   - Forge slots are assumed maxed.
   - **Quick Forge:** every Forge figure is calculated twice, with 30% off and with none, and the page has a switch between the two.
   - Values that only filter or re-sort the lists, starting with available capital, are typed into the page and saved in that browser. They don't follow the user between devices.

   **Live refresh**
   - A button fetches the current Bazaar straight from Hypixel in the browser. Hypixel allows this (checked 2026-12-22), and each press downloads about 0.5 MB.
   - It recalculates the flips and the Item page with the fresh prices. Everything based on history, such as baselines, volatility, competition and Skytrack figures, comes from the latest run. Forge and craft lists stay at the latest run's prices.
   - This needs the flip calculations in JavaScript as well as Python. Both versions must pass one shared set of test cases, so they can't drift apart.

   **Secrets**
   - `SITE_PASSWORD` and `DB_KEY` are stored as GitHub Actions secrets. GitHub never shows a secret again after it's saved.
   - Claude generates both on this laptop without printing them into the conversation. The user copies them into the password manager, which is the main copy. A text file in a separate private repository on the same account, `skyblock-bazaar-passwords`, is the spare.
   - The spare lives on the same account as the database. If the account is lost, both go together, which is why the password manager copy matters.

   **Build order**
   1. **Repository:** rewrite the commit emails, create the repository, push, set the secrets, change the order-book retention to 14 days.
   2. **Collector job:** restore, collect, save and keep-alive, checked with runs started by hand. Usable result: the database grows four times a day.
   3. **Website:** the data export, the pages, encryption and publishing, with the latest run's prices and the default settings. Usable result: the site replaces the workbook.
   4. **Settings on the page:** the Quick Forge switch and capital.
   5. **Live refresh:** the flip calculations in JavaScript, with the shared test cases.

   *Step 1 done 2026-12-22:* the history was rewritten, the repository was created and pushed, both secrets were set, and order books are kept for 14 days.

   *Step 2 done 2026-12-22:*
   - `.github/workflows/collect.yml` runs at the four times above and by hand. Each run tests, restores, collects, saves and rotates the copies, and does the weekly heartbeat.
   - New modules:
     - `vault` packs the database with gzip and AES-256-GCM, checks its integrity on the way in and out, and refuses a wrong key or a damaged file.
     - `config` reads `settings.toml`.
     - `heartbeat` updates the README line.
   - New commands: `collect --settings`, `vault pack|unpack` and `heartbeat`. The NEU commit check sends the job's token when one is set.
   - The `database` release was seeded from the local database: 7.2 MB packed, 29.6 MB unpacked after compaction, identical table by table after a round trip.
   - New dependency: `cryptography`, which step 3 also needs for the site's encryption.
   - Checked with three runs started by hand. All succeeded, and each took about a minute. The fourth copy triggered removal of the oldest. A backdated heartbeat line made the bot commit, and a queued run started from the same backdated commit added no second commit. The log shows step results and counts, never prices or secrets.
   - The packed file grows by about 0.8 MB per run, almost all of it order books. It levels off once those reach 14 days, at about 45 MB plus slow growth.

   *Step 3 done 2026-12-22:*
   - New module `website` exports everything the pages show as JSON, encrypts it into `data.bin` and the workbook into `workbook.bin`, and copies the pages from `skyblock/web`. New command: `site FOLDER`. The workflow builds the site after saving the database, then a second job publishes it on GitHub Pages.
   - Run order changed from the plan: the database is saved *before* the site is built, so a website failure never loses the new data. The previous site then stays up.
   - The salt is fixed rather than random, so the browser can keep the derived key (stored as a non-extractable key in IndexedDB) and still open the next run's files. The salt is unique to this site, so tables precomputed for other sites don't apply, and the password's strength makes guessing impractical either way.
   - To keep the workbook and the site from drifting, the Item layout (`workbook.ITEM_LAYOUT`), the About rows, the watched-item columns and the Make tab's routes are now shared data used by both. The workbook was compared cell by cell before and after: only the build time differed.
   - Pages: Today, Flip, Make, Item, Market, History and About, plus Lock and the workbook download. Data is inserted only as text, never as HTML, and the page sets a strict Content-Security-Policy. The Market page shows 12 columns by default, with a picker for the rest, and at most 500 rows; the History page shows the watched items until a filter is typed.
   - The Item chart follows the dataviz reference palette's first two colours (offer blue, order orange), with direct labels, a crosshair readout that also works with the arrow keys, and a table view.
   - Tests: Python checks the encryption, the export and the command. Node runs the page code against a site Python built, with a small fake browser: it logs in, opens every page, and checks headings line up with figures and that no page shows "undefined" or "NaN". It caught a real bug before release: the first login would have failed after unlocking. 16 planted bugs were all caught.
   - Not checked in a real browser before release, because none is installed on this laptop. The user's first visit is the visual check.

   *Step 4 done 2026-12-22:*
   - **Quick Forge switch:** the `site` command builds a second report with Quick Forge at 0, and the site carries its Forge list, Forge hours and mayor line. The switch then changes the Forge list, the Market and Item Forge hours and the mayor line. With `quick_forge = 0` in `settings.toml` there is nothing to switch, so it isn't shown. The switch is between the setting and none, so a different setting would show that value instead of 30%.
   - **Capital:** typed into the bar under the header, kept in the browser. `lists.capital_needs` (Python) gives each row the least capital to do it once and, for hourly measures, the capital for an hour of trading:
     - Active flips: one unit at the buy order; an hour is the existing "Capital for an hour".
     - Crafts: one craft's inputs; an hour is that times crafts bought per hour.
     - Patient flips and Forge: one unit or one job; not hourly. Forge rows say how many of your Forge slots the capital covers.
     - Rows that need more than the capital are left out, with a count. Hourly capacities above what the capital can trade in an hour are scaled in proportion, shown in italics, and the list re-sorts.
   - The site now carries every row of every list (about 2,100 on real data), because a capital can bring rows below the old cut-off of 50 into view. `data.bin` grew from about 330 kB to 610 kB.
   - The cut to "Rows per list" and Today's selection moved into the page (`web/lists.js`), and Python checks the result against `lists.today_selection` and the workbook's rows on every test run. Material routes follow the Forge rows on show.
   - 15 planted bugs were all caught; 177 tests pass. The workbook's routes were compared before and after the change and are identical.

   *Step 5 done 2026-12-22:*
   - **Refresh prices** in the header fetches the Bazaar from Hypixel in the browser and recalculates the active and patient flips (Flip and Today), the Market's price columns and the Item page. The status line and the Flip, Today and Market pages say the prices are live. A failed fetch leaves the run's prices and says why. After a refresh the button rests 20 seconds.
   - `web/live.js` ports the Bazaar parsing, the price parts of an item's profile (flip, realistic prices, highlights and flags), the Market columns that change with prices, and both flip strategies. Everything else comes from the run's export, which now also carries each item's 3-day and 7-day midpoint.
   - Items missing from a download keep the run's figures. Items new to the Bazaar wait for the next run, which gives them a name and history. The page says how many of each there were.
   - Python and JavaScript differ in small ways that the port copies:
     - Python rounds exact halves to even, so 1.125m reads "1.12m".
     - Python's float `//` can differ from a plain division: an exit of 1e9/7 fits 6 units under the 1b limit, not 7.
     - Products are taken in product ID order, as the job reads them, because two real products share a name.
   - Shared cases: `tests/fixtures/live_cases.json` holds made-up products and history that reach every branch. Python builds a site from them, `tests/js/live_check.mjs` recalculates it with the page's code, and every Market figure and every flip field, sentences included, must be equal.
   - On real data, the latest local snapshot was rebuilt as a download (2,263 items). Every Market cell and all 1,334 active and 259 patient flips matched exactly, in the same order. The page tests also pass on that real-data site.
   - The page's security policy allows connections only to the page itself and to `https://api.hypixel.net`, and a test ties it to the address in `live.js`.
   - 21 of 22 planted bugs were caught. The one missed rewrote `days7 === 0` as `!days7`, which can't change a result because the value is always a whole number. 182 tests pass.
   - Like the rest of the site, the fetch hasn't run in a real browser yet. The fake browser can't enforce cross-site rules or the security policy. Hypixel's cross-site header was checked on 2026-12-22.

   *Additions 2026-12-22, asked for by the user after step 5:*
   - **Forge time** is the Forge list's second column on the website, right after the action, so a job can be matched to the next login. It is text ("16 min", "3.1 h") and follows the Quick Forge switch. The workbook keeps its shared column layout, with Forge hours among the detail columns: an extra column on one list would misalign the sheets the lists share. A "back in … hours" ranking was considered and dropped: the user judges that.
   - **Buy now:** crafting and book-combining rows also show what the inputs cost taken at once from the lowest sell offers up, and the profit then. These are detail columns, from `book.fill`. They're n/a when the visible offers hold too few. On the latest local snapshot, Ultimate Bobbin Time V from four level III books cost 300.00m bought now against 270.49m with buy orders, and 199 of 472 rows would lose money bought now.
   - **Item page:** after Refresh prices, a "Cost to buy now" line walks the live sell offers for the quantity. `web/live.js` has a port of `book.fill`, checked against Python on the shared cases. The workbook's Item tab points to it, because it has no order books.
   - Bobbin Time is only on the Bazaar at levels III to V (Ultimate Bobbin Time), so 16 level I books can't be priced there.
   - **Headings stay in view:** long tables on the site scroll inside a box no taller than the window, so their sticky headings stay visible. A table box can scroll sideways, and a sticky heading can only stick inside its own box, so the box needs a height limit. The Market page already worked this way.
   - **vs 7-day replaces competition** as the sixth column of every list, on the site and in the workbook. It is the item's midpoint against its 7-day level (the output's for Forge and crafts), the figure the Market page and the spike rule use. It guards against overcommitting to something that is peaking. Competition moved to the end of the details, and Forge and craft details gained the output's 7-day offer. The user chose not to mark 7-day levels that rest on few days: they improve as runs add data.

   Afterwards, `update.bat` and the LibreOffice checks are retired. `update` and `check` still work locally for development, but daily use is the website only.

   *Done 2026-12-22:* `update.bat` is removed, and so is `.gitattributes`, which only kept the launcher's Windows line endings. The README's daily use is now the website, with the commands under "Running locally". The details never checked in LibreOffice are no longer an open task: the Item chart's gaps for days without data, number formats, the collapsed detail-column groups and the green fill. If the workbook download looks wrong in LibreOffice, it gets fixed then.

6. **Later:**
   - Price alerts for watched items.
   - Optional current positions, valued at today's prices.

**Kept from v1:**

- Snapshot parsing and atomic storage.
- The Skytrack fetchers and intraday counting.
- The layout ideas you approved: all inputs in one place, and today's price next to the 3-day average.

**Retired from v1:**

- The fill-share assumptions.
- The session planner's allocation, which depended on them.

## 12. Settled decisions

- **Spreadsheet app:** LibreOffice Calc on the Windows PC. The workbook also stays compatible with Google Sheets and Excel. From phase 5 the workbook is a download from the website.
- **Auction House:** out of scope. Forge recipes that involve Auction House items are listed but not priced.
- **Forge time:** Quick Forge (−30%) and the mayor's Molten Forge (−25%) multiply. A Perfect gemstone under Cole reads 10h 30m.
- **Bazaar limits:** 1.125% tax, 21 order slots, at most 1b coins in sell offers at once.
- **Unlocks:** every recipe is assumed unlocked, and crystals count as free.
- **Routine:** until phase 5, `update` runs about once a day from a desktop shortcut. From phase 5, GitHub collects four times a day and the user only opens the website. No scheduled jobs run on the user's own machines.
- **Interface:** one workbook until phase 5, then one password-protected website. No trade logging, and no assumed share of market flow.
