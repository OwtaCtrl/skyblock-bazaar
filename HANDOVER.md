# Handover (2026-12-17)

Read first: `PLAN.md`, the agreed design, phases and settled decisions. Section 11 has a "Done" note for every phase, with the decisions made while building it. Then `README.md` for commands and the workbook.

## State

- Phases 0 to 4 are committed on `main`. The latest commit is `b82da72` (phase 4, strategies).
- **Uncommitted, built and tested:** wide spreads are now highlighted instead of hidden. The changes are in `profile.py`, `settings.py`, `strategies/*`, `lists.py`, `workbook.py`, `tests/test_strategies.py` and the docs. The user hasn't said yet whether to commit it. Ask before committing.
- 149 offline tests pass. The bug-injection script holds 27 planted bugs, and the tests catch all 27 (rerun 2026-12-17, after the wide-spread change).
- `outputs/Skyblock.xlsx` is current: rebuilt offline after the wide-spread change.

## Still open

- **Check in LibreOffice on the Windows PC.** There's no LibreOffice on this Mac. The Item formulas were checked with the `formulas` package, installed temporarily into `.venv` and removed again. Still unchecked:
  - The Item chart, especially whether days without data show as gaps.
  - Number formats.
  - The collapsed detail-column groups on Flip and Make.
  - The green highlight fill.
- **v1 isn't retired yet.** PLAN.md and README.md say phase 4 replaces v1 (`bazaar.py`, `session_plan.py`, `bazaar.sqlite3`, and the v1 tests `tests/test_v1_*.py`). Nothing has been removed. Ask the user before deleting: `bazaar.sqlite3` holds their old daily history. Also check whether anything in `skyblock/` still imports v1. Nothing should.
- **Phase 5 (PLAN.md section 11) is "later":** price alerts for watched items, background collection on the home PC, and optional current positions on Settings. The user hasn't picked the next phase. Plan it with them before writing code. Docker came up and was parked. It is worth revisiting with background collection: it would mean Docker Desktop and WSL2 on the PC, a timezone setting, and the launcher opening the file from outside the container.
- **History builds up over time.** Only 16 items have Skytrack history: the 12 watched gems, plus Rough Jade, Enchanted Diamond, Divan Powder Coating and Revenant Fragment, fetched during earlier testing. Every other item gets one Hypixel sample per `update`. Until about a week of daily runs exists, most rows say "No price history yet". Spikes can't be detected, and patient-flip exits rest on today's offer.

## Working rules (from the user)

- Use only the project `.venv` (`.venv/bin/python`, `.venv/bin/skyblock`). Never run or touch the global Python.
- Commit only when asked, on `main`. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The old v1 workbooks in `outputs/` stay out of git (`outputs/` is ignored).
- No scheduled jobs on the user's own machines, and don't open the workbook (`update --no-open`). The user plays on a Windows PC with LibreOffice and no Excel.
- Plan first, then build. Avoid adding fixes on top of fixes. Keep the interface simple.
- Don't assume what share of market flow the user captures. Show flow and competition, and let the user judge.
- Don't hide market anomalies the user could profit from, such as wide spreads. Highlight them. The player base is young and impulsive, and the user trades on that. Only doubts about the price itself keep a row off Today: spikes, thin tops and empty sides.
- No trade logging. One workbook. Auction House items are out of scope.

## Game facts that are settled

- Tax is 1.125% (free Bazaar Flipper level). 21 order slots. At most 1b coins in sell offers at once. At most 71,680 units per buy order. Orders expire after 7 days. Daily order-value limit 15b (wiki, unconfirmed).
- Forge time = base × (1 − 0.30 Quick Forge) × (1 − mayor's reduction). The reductions multiply. A Perfect gem takes 10h 30m under Cole. The user has 7 Forge slots (the default setting).
- Mayor is Cole (Molten Forge −25%, Mining Fiesta), minister Aatrox, as of 2026-12-17.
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
- `cli`: the `update`, `check`, `collect` and `status` commands. `update.bat` is the Windows launcher, kept with CRLF line endings by `.gitattributes`.
- `pyproject.toml` declares the packages `skyblock` and `skyblock.strategies`. Add any new subpackage there.

## Testing

- Run `.venv/bin/python -m unittest discover -s tests`. The tests are offline.
- `tests/support.py` holds `FakeNet`, `neu_zip` and the `ENCHANTS` fixture. Fixtures are refreshed with `tests/make_fixtures.py`.
- `tests/test_strategies.py` builds made-up markets through `profile.build()` with its `Market` helper.
- After each phase, inject bugs on purpose and confirm the tests fail.
  - Copy `skyblock/` and `tests/` to a temporary folder for each bug, apply one text replacement, and run the tests there with `PYTHONPATH` set to the copy.
  - The script lived in the session scratchpad, which may have been cleared. It's about 40 lines to rewrite.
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
