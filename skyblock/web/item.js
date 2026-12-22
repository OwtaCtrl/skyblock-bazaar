// The Item page's figures, computed like the workbook's Item tab formulas.
// The layout (data.item_layout) comes from skyblock/workbook.py's ITEM_LAYOUT, plus the
// cost to buy now (skyblock/website.py's BUY_NOW), which needs the live order book.

import { format } from "./format.js";
import { fill } from "./live.js";

export function columnIndex(market) {
  return Object.fromEntries(market.columns.map((column, index) => [column.header, index]));
}

// The market row for a name or product ID, ignoring capitals and surrounding spaces; -1 if none.
export function findProduct(market, typed) {
  const wanted = String(typed ?? "").trim().toLowerCase();
  if (!wanted) return -1;
  const column = columnIndex(market);
  const byName = market.rows.findIndex((row) => String(row[column["Name"]]).toLowerCase() === wanted);
  if (byName >= 0) return byName;
  return market.rows.findIndex((row) => String(row[column["Product ID"]]).toLowerCase() === wanted);
}

// What buying `quantity` now from the sell offers costs: {value, note}. `live` is null before
// Refresh prices, and `book` null when the item wasn't in the download.
function buyNow(quantity, live, book) {
  if (!live) return { value: "n/a", note: "Click Refresh prices to see it" };
  if (!book) return { value: "n/a", note: "Not in the latest download" };
  if (!book.asks.length) return { value: "n/a", note: "No sell offers right now" };
  const taken = fill(book.asks, quantity);
  if (!taken.complete) {
    return { value: "n/a", note: `The visible sell offers hold only ${format(taken.units, "int")} units` };
  }
  return { value: taken.coins, note: `From the live sell offers, up to ${format(taken.worst, "one")} each` };
}

// Sections of {label, value, format, note} for one market row and quantity. `live` is the
// latest refresh, if any, and `book` the item's order book in it.
export function itemLines(layout, market, rowIndex, quantity, settings, { live = null, book = null } = {}) {
  const column = columnIndex(market);
  const row = market.rows[rowIndex];
  const values = {};
  return layout.map((section) => ({
    title: section.title,
    lines: section.lines.map((line) => {
      const source = line.source;
      let value;
      if (typeof source === "string") {
        value = row[column[source]];
        if (value === null || value === undefined || value === "") {
          value = line.name === "warnings" ? "None" : "n/a";
        }
      } else if (source[0] === "per") {
        const base = values[source[1]];
        value = typeof base === "number" ? (base > 0 ? quantity / base : "no trades") : "n/a";
      } else if (source[0] === "times") {
        const base = values[source[1]];
        value = typeof base === "number" ? quantity * base : "n/a";
      } else if (source[0] === "orders") {
        value = Math.ceil(quantity / settings.max_units_per_buy_order);
      } else if (source[0] === "buy_now") {
        const now = buyNow(quantity, live, book);
        values[line.name] = now.value;
        return { ...line, ...now };
      } else {
        value = "n/a";
      }
      values[line.name] = value;
      return { ...line, value };
    }),
  }));
}

// {days, offer, order} for the chart: one entry per day of the window, null where there is no data.
export function chartSeries(history, productId) {
  const byDay = new Map((history.items[productId] || []).map((entry) => [entry[0], entry]));
  return {
    days: history.days,
    offer: history.days.map((day) => byDay.get(day)?.[1] ?? null),
    order: history.days.map((day) => byDay.get(day)?.[2] ?? null),
  };
}
