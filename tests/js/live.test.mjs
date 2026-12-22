// Live refresh pieces that the Python comparison in tests/test_website.py can't reach on its own:
// Python's rounding rules, and downloads that differ from the run's products.

import assert from "node:assert/strict";
import { test } from "node:test";

import { coins, duration, parseBazaar, pct, pyFixed, pyRound, refresh } from "../../skyblock/web/live.js";

test("halves round to even, as in Python", () => {
  assert.deepEqual([0.5, 1.5, 2.5, 122.5, -1.5].map(pyRound), [0, 2, 2, 122, -2]);
  assert.deepEqual([0.49, 0.51, 7, 998.4999999999999].map(pyRound), [0, 1, 7, 998]);
});

test("fixed decimals round exact halves to even and nothing else", () => {
  assert.equal(pyFixed(1.125, 2), "1.12");     // exactly half: to even
  assert.equal(pyFixed(1.375, 2), "1.38");
  assert.equal(pyFixed(2.5, 0), "2");
  assert.equal(pyFixed(3.5, 0), "4");
  assert.equal(pyFixed(1.005, 2), "1.00");     // 1.005 is stored a little below the half
  assert.equal(pyFixed(0.125, 1), "0.1");      // 0.125 is exact, but not a tie at one decimal
  assert.equal(pyFixed(1234567.25, 1, true), "1,234,567.2");
  assert.equal(pyFixed(-0.04, 1), "-0.0");     // Python keeps the sign
  assert.equal(pyFixed(999.95, 1, true), "1,000.0"); // stored a little above the half
  assert.equal(pyFixed(0.45, 1), "0.5");       // also above
  assert.equal(pyFixed(0.35, 1), "0.3");       // below
});

test("coins, percentages and durations read as in skyblock/fmt.py", () => {
  assert.equal(coins(1125000), "1.12m");
  assert.equal(coins(1500000000), "1.50b");
  assert.equal(coins(56246.7), "56.2k");
  assert.equal(coins(6160.6), "6,160.6");
  assert.equal(coins(null), "n/a");
  assert.equal(pct(0.0857), "+8.6%");
  assert.equal(pct(-0.168), "-16.8%");
  assert.equal(pct(0), "+0.0%");
  assert.equal(duration(0.001), "1 min");
  assert.equal(duration(0.975), "58 min");
  assert.equal(duration(16.8), "16.8 h");
  assert.equal(duration(168), "7.0 days");
  assert.equal(duration(null), "never (no trades)");
});

test("a download that isn't a Bazaar snapshot is refused", () => {
  assert.throws(() => parseBazaar({ success: false, products: {} }), /didn't contain a Bazaar/);
  assert.throws(() => parseBazaar({ success: true, products: {} }), /didn't contain a Bazaar/);
  assert.throws(() => parseBazaar({ success: true, products: [] }), /didn't contain a Bazaar/);
  assert.throws(() => parseBazaar(null), /didn't contain a Bazaar/);
  const one = { A: { buy_summary: [], sell_summary: [], quick_status: { buyVolume: 0, buyOrders: 0,
    sellVolume: 0, sellOrders: 0, buyMovingWeek: 0, sellMovingWeek: 0 } } };
  assert.throws(() => parseBazaar({ success: true, lastUpdated: "soon", products: one }), /valid time/);
  assert.equal(parseBazaar({ success: true, lastUpdated: 1, products: one }).products.size, 1);
});

test("items missing from a download keep the run's figures; new items wait for the next run", () => {
  const headers = ["Product ID", "Name", "Lowest offer", "Highest order", "3-day offer",
                   "7-day offer", "Days of history", "Usual daily move", "Offer changes/h",
                   "Order changes/h", "Warnings"];
  const level = (price) => [{ amount: 100, pricePerUnit: price, orders: 1 }];
  const status = { buyVolume: 100, buyOrders: 1, sellVolume: 100, sellOrders: 1,
                   buyMovingWeek: 16800, sellMovingWeek: 16800 };
  const data = {
    settings: { tax_rate: 0.01125, thin_top_minutes: 10, wide_spread: 0.5, spike_sigmas: 2,
                spike_min_move: 0.03, max_units_per_buy_order: 71680, order_slots: 21,
                sell_offer_cap_coins: 1e9, min_return: 0.01, active_max_hours: 1,
                patient_min_profit: 1e6 },
    market: { columns: headers.map((header) => ({ header })), rows: [
      ["KEPT", "Kept", 10, 9, null, null, 0, null, null, null, ""],
      ["GONE", "Gone", 20, 18, null, null, 0, null, null, null, "old"],
    ] },
    baseline_mids: {},
    lists: { active: { key: "active", detail_columns: [], rows: [] },
             patient: { key: "patient", detail_columns: [], rows: [] } },
  };
  const live = refresh(data, { success: true, lastUpdated: 5, products: {
    KEPT: { buy_summary: level(12), sell_summary: level(10), quick_status: status },
    BRAND_NEW: { buy_summary: level(1), sell_summary: level(0.5), quick_status: status },
  } });
  assert.deepEqual([live.missing, live.unknown, live.skipped], [1, 1, 0]);
  assert.deepEqual(live.market.rows[0].slice(0, 4), ["KEPT", "Kept", 12, 10]);
  assert.deepEqual(live.market.rows[1], data.market.rows[1]);
  assert.deepEqual(live.lists.active.rows.map((row) => row.product_id), ["KEPT"]);
  assert.equal(data.market.rows[0][2], 10, "the run's data is left alone");
});
