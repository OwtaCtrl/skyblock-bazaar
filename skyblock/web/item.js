// The Item page's figures, computed like the workbook's Item tab formulas.
// The layout (data.item_layout) comes from skyblock/workbook.py's ITEM_LAYOUT.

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

// Sections of {label, value, format, note} for one market row and quantity.
export function itemLines(layout, market, rowIndex, quantity, settings) {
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
