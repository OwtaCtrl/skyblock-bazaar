import assert from "node:assert/strict";
import { test } from "node:test";

import { todaySelection, viewList } from "../../skyblock/web/lists.js";

function row(action, rank, { flagged = false, highlight = false, min = null, hour = null } = {}) {
  return { action, product_id: action, rank, values: [rank, 1, 2, 3, 4, 5, 6], flagged, highlight,
           min_capital: min, hour_capital: hour, warnings: "", reason: "", details: [] };
}

const actions = (rows) => rows.map((r) => r.action);

test("Today skips doubtful rows and counts those ranked above (as tests/test_strategies.py)", () => {
  const active = [row("A", 9, { flagged: true }), row("B", 8, { highlight: true }),
                  row("C", 7, { flagged: true }), row("D", 6), row("E", 5)];
  const picked = todaySelection(active, 2);
  assert.deepEqual(actions(picked.shown), ["B", "D"]);
  assert.equal(picked.skipped, 2);
  const forge = todaySelection([row("F", 1, { flagged: true })], 2);
  assert.deepEqual(forge, { shown: [], skipped: 1 });
});

test("without a capital the list is the workbook's, cut to the row limit", () => {
  const list = { key: "active", rows: [row("A", 9), row("B", 8, { flagged: true }), row("C", 7)] };
  const shown = viewList(list, { limit: 2, todayRows: 5 });
  assert.deepEqual(actions(shown.rows), ["A", "B"]);
  assert.equal(shown.more, 1);
  assert.equal(shown.hidden, 0);
  assert.equal(shown.capped, 0);
  assert.deepEqual(actions(shown.today), ["A", "C"]);
  assert.equal(shown.todaySkipped, 1);
  assert.deepEqual(shown.rows[0].values, list.rows[0].values);   // figures unchanged
});

test("rows needing more than the capital are left out", () => {
  const list = { key: "patient", rows: [row("A", 9, { min: 500 }), row("B", 8, { min: 100 }),
                                        row("C", 7)] };
  const shown = viewList(list, { capital: 200, limit: 10 });
  assert.deepEqual(actions(shown.rows), ["B", "C"]);   // no need known: never left out
  assert.equal(shown.hidden, 1);
  assert.equal(viewList(list, { capital: 500, limit: 10 }).hidden, 0);   // exactly enough
});

test("hourly capacity shrinks with capital below an hour of trading, and the list re-sorts", () => {
  const list = { key: "active", rows: [row("A", 900, { min: 10, hour: 1000 }),
                                       row("B", 500, { min: 10, hour: 100 }),
                                       row("C", 400)] };
  const shown = viewList(list, { capital: 250, limit: 10, todayRows: 1 });
  assert.deepEqual(actions(shown.rows), ["B", "C", "A"]);   // A drops from 900 to 225
  const [b, , a] = shown.rows;
  assert.equal(b.capped, false);
  assert.equal(a.capped, true);
  assert.equal(a.rank, 225);          // 900 × 250 / 1,000
  assert.equal(a.values[0], 225);     // the shown figure follows
  assert.equal(a.uncapped, 900);
  assert.deepEqual(a.values.slice(1), [1, 2, 3, 4, 5, 6]);
  assert.equal(list.rows[0].rank, 900, "the exported data is left alone");
  assert.equal(shown.capped, 1);
  assert.deepEqual(actions(shown.today), ["B"]);
});

test("ties after capping fall back to the action, as Python's ranking does", () => {
  const list = { key: "craft", rows: [row("Zed", 100), row("Amy", 200, { hour: 400 })] };
  assert.deepEqual(actions(viewList(list, { capital: 200, limit: 5 }).rows), ["Amy", "Zed"]);
});

test("Forge rows say how many jobs the capital covers", () => {
  const list = { key: "forge", rows: [row("A", 9, { min: 30 }), row("B", 8, { min: 10 })] };
  const shown = viewList(list, { capital: 75, limit: 5, forgeSlots: 7 });
  assert.equal(shown.rows[0].note, "Your capital covers 2 of 7 jobs.");
  assert.equal(shown.rows[1].note, null);   // 7 jobs fit
  assert.equal(viewList(list, { limit: 5 }).rows[0].note, null);
});
