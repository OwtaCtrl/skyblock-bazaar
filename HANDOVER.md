# Handover (2026-12-17)

Read first: `PLAN.md`, the agreed design, phases and settled decisions. Then `README.md` for commands.

## State

- Phases 0 to 3 are committed on `main`. See PLAN.md section 11 for what each phase did.
- **Still to check on the Windows PC:** open `outputs\Skyblock.xlsx` in LibreOffice and look at the Item chart and the number formats. No LibreOffice on this Mac; the formulas were checked with the `formulas` package, installed temporarily and removed again.
- Phase 4 (strategies) is built and tested but **not committed**. Commit only when the user asks. See PLAN.md section 11.
- **Next:** wait for the user's feedback after real use. Phase 5 items (alerts, background collection, positions) are "later". Docker was considered and parked until background collection.

## Working rules (from the user)

- Use only the project `.venv` (`.venv/bin/python`, `.venv/bin/skyblock`). Never touch the global Python.
- Commit only when asked. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- No scheduled jobs on the user's own machines. The user plays on a Windows PC with LibreOffice and no Excel.
- Plan first, then build. Avoid adding fixes on top of fixes. Keep the interface simple.
- Don't assume what share of market flow the user captures. Show flow and competition, and let the user judge.
- No trade logging. One workbook. Auction House items are out of scope.

## Game facts that are settled

- Tax is 1.125% (free Bazaar Flipper level). 21 order slots. At most 1b coins in sell offers at once. At most 71,680 units per buy order. Orders expire after 7 days. Daily order-value limit 15b (wiki, unconfirmed).
- Forge time = base × (1 − 0.30 Quick Forge) × (1 − mayor's reduction). The reductions multiply. A Perfect gem takes 10h 30m under Cole.
- Mayor is Cole (Molten Forge −25%, Mining Fiesta), minister Aatrox, as of 2026-12-17.
- Crystals count as free, and all recipes count as unlocked. Main gems: Jade, Sapphire, Amber, Amethyst, Topaz, with Ruby as a reference.
- The user's benchmark: combining 16 level I books into a level V for about 2–2.5m.

## Code map (`skyblock/` package, database `skyblock.sqlite3`)

- `hypixel`, `neu`, `skytrack`, `http`: fetching and parsing.
  - Hypixel's `buy_summary` is the ask side (sell offers). Here, ask = lowest sell offer and bid = highest buy order.
  - NEU writes `INK_SACK-3` where Hypixel writes `INK_SACK:3`, and NEU recipes come in two formats.
- `store`: the schema, with documented retention. `collect`: per-source steps with a 20-hour freshness rule.
- `book`, `history`, `rules`, `market`, `profile`, `settings`, `fmt`: phase 2 calculations.
  - `profile.build()` is the per-item result for phases 3 and 4.
  - `check.py` renders it for the terminal.
- `settings` holds the Settings tab's field list, `parse()` with validation and `DEFAULT_WATCHED`. `workbook` builds every tab from a `Report`, and `read_inputs()` reads the user's inputs back. `update` handles locks, read-back, fetching, building, saving with a backup, and opening the file.
- `strategies/`: `Row`, the shared row (its `flagged` field means the price itself is in doubt), and `forge`, `flip` and `craft`. `plans.run()` runs them all. `lists.py` writes them to the Flip, Make and Today tabs.
- NEU's `constants/enchants.json` is read from the same zip into the `enchant_costs` table.
- `cli`: the `update`, `check`, `collect` and `status` commands. `update.bat` is the Windows launcher, kept with CRLF line endings by `.gitattributes`.
- The workbook goes to `outputs/Skyblock.xlsx`, which git ignores.
- v1 (`bazaar.py`, `session_plan.py`, `bazaar.sqlite3`) is untouched until phase 4 replaces it.

## Testing

- Run `.venv/bin/python -m unittest discover -s tests`. The tests are offline.
- `tests/support.py` holds `FakeNet` and `neu_zip`. Fixtures are refreshed with `tests/make_fixtures.py`.
- After each phase, the practice has been to inject bugs on purpose and confirm the tests fail. Test modules bind imports when first loaded, so inject bugs into fresh processes only. Copying `skyblock/` and `tests/` to a temporary folder for each bug works well.
- Tests must stay offline. Default arguments bind at import, so don't default a parameter to `http.fetch_json`. Look it up at call time, as `update.run` does, or a patch won't reach it.

## Findings worth remembering

- Some NPC sell prices are placeholders (Slimerald: 1). Flawless Ruby's NPC price is 1.536m.
- 42 of NEU's 124 Forge recipes can be priced from the Bazaar.
- Perfect Ruby's daily midpoint swings about 9% a day, so the volatility figures are real, not a bug.
