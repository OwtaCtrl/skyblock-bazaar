import assert from "node:assert/strict";
import { test } from "node:test";

import { chartSeries, findProduct, itemLines } from "../../skyblock/web/item.js";

const market = {
  columns: ["Product ID", "Name", "Lowest offer", "Highest order", "Instant buys/h",
            "Instant sells/h", "Flip profit", "Warnings"].map((header) => ({ header })),
  rows: [
    ["ENCHANTED_DIAMOND", "Enchanted Diamond", 1620.5, 1500, 400, 0, 90.2, ""],
    ["INK_SACK:3", "Cocoa Beans", 3.2, null, 5000, 2500, null, "Thin top"],
  ],
};

const layout = [
  { title: "Prices", lines: [
    { name: "ask", source: "Lowest offer" },
    { name: "bid", source: "Highest order" },
  ] },
  { title: "Flow", lines: [
    { name: "buys", source: "Instant buys/h" },
    { name: "sells", source: "Instant sells/h" },
    { name: "buy_time", source: ["per", "sells"] },
    { name: "sell_time", source: ["per", "buys"] },
    { name: "orders", source: ["orders"] },
    { name: "cost", source: ["times", "bid"] },
    { name: "profit_total", source: ["times", "profit"] },
  ] },
  { title: "Flip", lines: [{ name: "profit", source: "Flip profit" }] },
  { title: "Warnings", lines: [{ name: "warnings", source: "Warnings" }] },
];

const settings = { max_units_per_buy_order: 71680 };

function values(rowIndex, quantity) {
  return Object.fromEntries(itemLines(layout, market, rowIndex, quantity, settings)
    .flatMap((section) => section.lines.map((line) => [line.name, line.value])));
}

test("items are found by name or product ID, ignoring capitals and spaces", () => {
  assert.equal(findProduct(market, "Enchanted Diamond"), 0);
  assert.equal(findProduct(market, "  enchanted diamond "), 0);
  assert.equal(findProduct(market, "ink_sack:3"), 1);
  assert.equal(findProduct(market, "Enchanted"), -1);
  assert.equal(findProduct(market, ""), -1);
  assert.equal(findProduct(market, null), -1);
});

test("quantities give times, orders and totals like the workbook's formulas", () => {
  const figures = values(0, 200);
  assert.equal(figures.ask, 1620.5);
  assert.equal(figures.sell_time, 0.5);           // 200 units at 400 instant buys an hour
  assert.equal(figures.buy_time, "no trades");    // nobody sells instantly
  assert.equal(figures.cost, 300000);
  assert.equal(figures.orders, 1);
  assert.equal(figures.warnings, "None");
  assert.equal(values(0, 71681).orders, 2);
});

test("a figure that comes after a later line is still n/a, never NaN", () => {
  // profit_total is listed before profit, as a layout mistake would put it.
  assert.equal(values(0, 10).profit_total, "n/a");
});

test("blank market cells read n/a and spread into what depends on them", () => {
  const figures = values(1, 10);
  assert.equal(figures.bid, "n/a");
  assert.equal(figures.cost, "n/a");
  assert.equal(figures.profit, "n/a");
  assert.equal(figures.warnings, "Thin top");
  assert.equal(figures.buy_time, 0.004);
});

test("the cost to buy now walks the live sell offers, after Refresh prices only", () => {
  const withBuyNow = [{ title: "Flow", lines: [{ name: "buy_now", source: ["buy_now"] }] }];
  const line = (quantity, options) => itemLines(withBuyNow, market, 0, quantity, settings, options)[0].lines[0];
  const live = { books: new Map() };
  const book = { asks: [[1620.5, 10, 1], [1700, 5, 2]], bids: [] };
  assert.deepEqual([line(16).value, line(16).note], ["n/a", "Click Refresh prices to see it"]);
  assert.deepEqual([line(16, { live }).value, line(16, { live }).note], ["n/a", "Not in the latest download"]);
  assert.equal(line(12, { live, book }).value, 10 * 1620.5 + 2 * 1700);
  assert.equal(line(12, { live, book }).note, "From the live sell offers, up to 1,700.0 each");
  assert.equal(line(10, { live, book }).note, "From the live sell offers, up to 1,620.5 each");
  assert.deepEqual([line(16, { live, book }).value, line(16, { live, book }).note],
                   ["n/a", "The visible sell offers hold only 15 units"]);
  assert.equal(line(1, { live, book: { asks: [], bids: [] } }).note, "No sell offers right now");
});

test("the chart has a slot for every day, with gaps where there is no data", () => {
  const history = { days: ["2026-12-20", "2026-12-21", "2026-12-22"],
                    items: { ENCHANTED_DIAMOND: [["2026-12-20", 1600, 1490, 1545, 288],
                                                 ["2026-12-22", 1620, 1500, 1560, 12]] } };
  assert.deepEqual(chartSeries(history, "ENCHANTED_DIAMOND"),
                   { days: history.days, offer: [1600, null, 1620], order: [1490, null, 1500] });
  assert.deepEqual(chartSeries(history, "MISSING").offer, [null, null, null]);
});
