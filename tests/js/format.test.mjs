import assert from "node:assert/strict";
import { test } from "node:test";

import { age, compact, format, isNumeric, localTime, parseCoins } from "../../skyblock/web/format.js";

test("numbers follow the workbook's formats", () => {
  assert.equal(format(1234567.89, "int"), "1,234,568");
  assert.equal(format(1234.56, "one"), "1,234.6");
  assert.equal(format(0.5, "two"), "0.50");
  assert.equal(format(0.0857, "pct"), "8.6%");
  assert.equal(format(-0.031, "pct"), "-3.1%");
  assert.equal(format(12, "text"), "12");
});

test("blanks stay blank and text stays text", () => {
  for (const blank of [null, undefined, ""]) assert.equal(format(blank, "int"), "");
  assert.equal(format("n/a", "int"), "n/a");
  assert.equal(format("no trades", "two"), "no trades");
  assert.equal(format("2026-12-22", "date"), "2026-12-22");
  assert.equal(format(true, "text"), "Yes");
});

test("only number formats are right-aligned", () => {
  assert.deepEqual(["int", "one", "two", "pct", "text", "date"].map(isNumeric),
                   [true, true, true, true, false, false]);
});

test("ages read naturally", () => {
  const now = Date.UTC(2026, 11, 22, 12, 0);
  assert.equal(age(now - 5 * 60000, now), "5 min");
  assert.equal(age(now - 3 * 3600000, now), "3 h");
  assert.equal(age(now - 3 * 86400000, now), "3 days");
  assert.equal(age(now + 60000, now), "0 min");
  assert.equal(age(null, now), "");
});

test("coins are read the way players write them", () => {
  assert.equal(parseCoins("1.5b"), 1.5e9);
  assert.equal(parseCoins(" 250M "), 250e6);
  assert.equal(parseCoins("40k"), 40e3);
  assert.equal(parseCoins("1,000,000"), 1e6);
  assert.equal(parseCoins("2 000 000"), 2e6);
  assert.equal(parseCoins(".5b"), 5e8);
  assert.equal(parseCoins("0"), 0);
  for (const blank of ["", "   ", null, undefined]) assert.equal(parseCoins(blank), null);
  for (const bad of ["-5m", "1.5bn", "lots", "1e9", "5m5"]) assert.ok(Number.isNaN(parseCoins(bad)), bad);
});

test("times are local and minute-precise", () => {
  assert.match(localTime(Date.UTC(2026, 11, 22, 14, 17)), /^2026-12-2[123] \d\d:17$/);
  assert.equal(localTime(null), "never");
  assert.equal(compact(2500000), "2.5M");
});
