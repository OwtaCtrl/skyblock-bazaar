# Handover (2026-12-22)

Read first: `PLAN.md`, the agreed design, phases and settled decisions. Section 11 has a "Done" note for every phase, with the decisions made while building it. Then `README.md` for commands and the workbook.

## State

- Phases 0 to 5 are committed on `main`.
- **Version 1 is retired** (2026-12-17, the user chose this before phase 5). `bazaar.py`, `session_plan.py` and `tests/test_v1_*.py` are removed, and `pyproject.toml` no longer lists them. `bazaar.sqlite3` is archived, outside git, at `outputs/v1/bazaar.sqlite3`. Its 2026-12-14 snapshot (1,915 products with a price) was copied into `price_samples` as `hypixel` history. PLAN.md (phase 4) and README.md record this. Check `git log` to see whether the retirement is committed yet.
- 189 offline tests pass, including the website's JavaScript tests (run through `tests/test_website.py`, which needs Node.js; it skips them without it). The phase 4 bug-injection script holds 27 planted bugs, and each phase 5 step had its own planted-bug run; all were caught.
- `outputs/Skyblock.xlsx` is a local development build and is no longer kept current. The workbook the user gets is the website's download.

## Still open

- **The LibreOffice checks were retired with `update.bat`** (2026-12-22, PLAN.md phase 5). The workbook is now a download from the website. The Item formulas were checked with the `formulas` package. Never checked in LibreOffice: the Item chart (gaps for days without data), number formats, the collapsed detail-column groups and the green fill. Fix them if the user reports a problem.
- **Phase 5 (agreed 2026-12-22, PLAN.md section 11) is built:** collection on GitHub Actions four times a day, the full database encrypted on a release, and a password-protected GitHub Pages website that replaces the workbook. Price alerts and positions moved to "Later" (phase 6), which needs the user's OK before it starts.
- **Accounts and this laptop's setup are in `LOCAL.md`,** which git ignores and is never pushed. Read it before any git or GitHub step. The repository will be public, so never put account names, email addresses or machine details into tracked files.
- **Phase 5 progress:** the history was rewritten and the public repository created and pushed on 2026-12-22. `main` tracks `origin/main`. The secrets `SITE_PASSWORD` and `DB_KEY` are set on the repository, and full order books are kept for 14 days. Steps 2 (the collector job), 3 (the website on GitHub Pages), 4 (capital and the Quick Forge switch on the page) and 5 (Refresh prices) are built: see PLAN.md and README "On GitHub". `update.bat` and the LibreOffice checks are retired. After that came the Forge time column and the buy-now figures (PLAN.md phase 5, "Additions"). Nothing agreed is left. Phase 6 ("Later": price alerts, positions) has no plan yet: plan it with the user before building anything.
  - **The user chose to keep "Remember on this computer" ticked by default** (2026-12-22), after hearing that it lets anyone using that browser open the site.
  - **The website has not been seen in a real browser yet;** there is none on this laptop. The page code is tested in Node with a fake browser. Ask the user what looks wrong on their first visit, and whether Refresh prices works: the fake browser can't enforce cross-site rules or the page's security policy.
  - **The job is now the only writer of the database.** The local `skyblock.sqlite3` was the seed and is no longer updated. Never upload a local copy over the job's.
  - **Before pushing,** run `git pull --rebase`: the job pushes a heartbeat commit once a week.
- **Spike rule to calibrate around 2026-12-27.** A row counts as a spike when it is at least `spike_sigmas` (2) usual daily moves and at least 3% from its 7-day level. On 2026-12-22 only 17 items had a usual daily move, so it barely fired. Once most items have one, count how many rows it keeps off Today and let the user choose `spike_sigmas` (settable in `settings.toml`). The user asked whether the bar is too low.
- **History builds up over time.** Only a handful of items have Skytrack history: the 12 watched gems, plus a few fetched while testing `check`, which fetches it for the items it checks. Every other item gets one Hypixel sample per `update`, plus the imported 2026-12-14 sample. So most items have a 3-day and 7-day level from a single day, and their rows say "Only 1 of the last 7 days have price history". Volatility needs more days, so spikes can't be detected yet. Patient-flip exits rest on that one older day and today's offer. This improves with each daily run.

## Working rules (from the user)

- Use only the project `.venv` (`.venv/bin/python`, `.venv/bin/skyblock`). Never run or touch the global Python.
- Commit and push to `main` at the end of each agreed build step once the tests pass, without asking (user decision 2026-12-22), then report what went out. New phases, history rewrites and anything touching secrets or visibility still need the user's OK. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The old v1 workbooks in `outputs/` stay out of git (`outputs/` is ignored).
- No scheduled jobs on the user's own machines. Jobs hosted on GitHub are fine. Don't open the workbook automatically (`update --no-open`). The user plays on a Windows PC with LibreOffice and no Excel.
- Plan first, then build. Avoid adding fixes on top of fixes. Keep the interface simple.
- Don't assume what share of market flow the user captures. Show flow and competition, and let the user judge.
- Don't hide market anomalies the user could profit from, such as wide spreads. Highlight them. The player base is young and impulsive, and the user trades on that. Only doubts about the price itself keep a row off Today: spikes, thin tops and empty sides.
- No trade logging. One workbook. Auction House items are out of scope.

## Game facts that are settled

- Tax is 1.125% (free Bazaar Flipper level). 21 order slots. At most 1b coins in sell offers at once. At most 71,680 units per buy order. Orders expire after 7 days. Daily order-value limit 15b (wiki, unconfirmed).
- Forge time = base × (1 − 0.30 Quick Forge) × (1 − mayor's reduction). The reductions multiply. A Perfect gem takes 10h 30m under Cole. The user has 7 Forge slots (the default setting).
- Mayor was Cole (Molten Forge −25%, Mining Fiesta) with minister Aatrox on 2026-12-17. By 2026-12-22 it was Paul. The tool reads the mayor from the API.
- Crystals count as free, and all recipes count as unlocked. Main gems: Jade, Sapphire, Amber, Amethyst, Topaz, with Ruby as a reference. Gem tiers go Rough → Flawed → Fine → Flawless (80 of each make one of the next, by crafting), then 5 Flawless + 1 crystal make a Perfect in the Forge.
- The user's benchmark: combining 16 level I books into a level V for about 2–2.5m.

## Code map (`skyblock/` package, database `skyblock.sqlite3`)

- `hypixel`, `neu`, `skytrack`, `http`: fetching and parsing.
  - Hypixel's `buy_summary` is the ask side (sell offers). Here, ask = lowest sell offer and bid = highest buy order.
  - NEU writes `INK_SACK-3` where Hypixel writes `INK_SACK:3`, and NEU recipes come in two formats.
  - `clean_text` strips Minecraft colour codes and icon glyphs.
  - `neu.parse_enchant_costs` reads `constants/enchants.json` from the same zip.
- `store`: the schema, with documented retention, plus the `enchant_costs` table. `collect`: per-source steps with a 20-hour freshness rule. `core=False` fetches Skytrack only.
- Calculations:
  - `book`, `history` and `rules` are pure functions. `market` loads data, including `Recipe`/`recipes()` and `fallback_name()` for books and essences. `fmt` formats numbers.
  - `profile.build()` is everything about one item at one quantity. A profile has three kinds of notes:
    - `highlights`: a wide spread, worth a look.
    - `flags`: reasons to doubt the price itself.
    - `data_notes`: missing or old data.
  - `check.py` renders a profile for the terminal.
- `settings`: the `Settings` dataclass, the Settings tab's `SECTIONS`/`FIELDS`, `parse()` with validation, and `DEFAULT_WATCHED`.
- `strategies/`:
  - `Row` is the shared row. Its `flagged` field keeps a row off Today; its `highlight` field shades it green.
  - `forge` handles recipes and material routes, `flip` handles active and patient flips, and `craft` handles recipes and book combining.
  - `plans.run()` runs them all.
- `lists.py` writes the strategy lists (Flip, Make, and the top rows on Today). Each list is a `ListSpec` with seven fixed columns, followed by grouped detail columns.
- `workbook.py` writes everything else from a `Report`: Today, Item, Settings, Market, History, Recipes and About. `read_inputs()` reads the user's Settings, watched items and Item inputs back.
- `update.py` handles locks, read-back, fetching, strategy runs, building, saving with a backup, and opening the file. `saved_settings()` lets `check` use the workbook's Settings.
- `cli`: the `update`, `check`, `collect`, `status`, `vault`, `heartbeat` and `site` commands.
- `website`: the site export, its encryption and the `site` command. `skyblock/web/` holds the pages, published as they are.
  - `web/lists.js` cuts the lists for capital and Today; Python checks it against `lists.today_selection`.
  - `web/live.js` is Refresh prices: a port of the Bazaar parsing, the price parts of `profile`, the Market price columns and `strategies/flip`. Change the flip or price rules in both languages. `LiveRefreshTest` compares them on the shared cases in `tests/fixtures/live_cases.json`.
- `pyproject.toml` declares the packages `skyblock` and `skyblock.strategies`. Add any new subpackage there.

## Testing

- Run `.venv/bin/python -m unittest discover -s tests`. The tests are offline.
- `tests/support.py` holds `FakeNet`, `neu_zip` and the `ENCHANTS` fixture. Fixtures are refreshed with `tests/make_fixtures.py`.
- `tests/test_strategies.py` builds made-up markets through `profile.build()` with its `Market` helper.
- After each phase, inject bugs on purpose and confirm the tests fail.
  - Copy `skyblock/` and `tests/` to a temporary folder for each bug, apply one text replacement, and run the tests there with `PYTHONPATH` set to the copy.
  - The script lived in the session scratchpad (path in `LOCAL.md`), which may have been cleared. It's about 40 lines to rewrite.
  - Test modules bind imports when first loaded, so only inject bugs in fresh processes.
- Tests must stay offline. Default arguments bind at import, so don't default a parameter to `http.fetch_json`. Look it up at call time, as `update.run` does, or a patch won't reach it.
- A live check is `.venv/bin/skyblock update --no-open`, about 8 to 12 seconds. `--offline` rebuilds in about 2 seconds.

## Findings worth remembering

- Some NPC sell prices are placeholders (Slimerald: 1). Flawless Ruby's NPC price is 1.536m.
- 42 of NEU's 124 Forge recipes can be priced from the Bazaar. Some take seconds (Umber Key, Tungsten Key), which is why the Forge minutes-per-job setting exists.
- Perfect Ruby's daily midpoint swings about 9% a day, so the volatility figures are real, not a bug.
- On 2026-12-17, crafting Flawed Ruby up costs about 4.8m per Perfect, against 9.5m buying Flawless. Rough would need 250 buy orders for 7 jobs, more than the 21 order slots.
- Enchanted Glowstone had a 134.7k bid against a 390k ask while trading over 700 units an hour: a real wide spread, now highlighted.
- Book combining leaves out levels whose NEU anvil XP cost at least doubles from the level below. Examples: Sharpness VI, Life Steal V, Dedication IV. This is inferred, not a confirmed game rule. Ultimate enchantments have no cost entry, so they stay in.
