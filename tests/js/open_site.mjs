// Opens a site that skyblock/website.py built, with the browser's own code, and prints a summary
// as JSON. Used by tests/test_website.py to check that Python and JavaScript agree.
// Usage: node tests/js/open_site.mjs SITE_FOLDER PASSWORD

import { readFile } from "node:fs/promises";
import { join } from "node:path";

import { deriveKey, openSealed, readData, WrongKey } from "../../skyblock/web/lock.js";
import { chartSeries, findProduct, itemLines } from "../../skyblock/web/item.js";
import { viewList } from "../../skyblock/web/lists.js";

const [folder, password] = process.argv.slice(2);
const key = await deriveKey(password);
try {
  const data = await readData(key, await readFile(join(folder, "data.bin")));
  const workbook = await openSealed(key, await readFile(join(folder, "workbook.bin")));
  const item = findProduct(data.market, data.default_item ?? data.market.rows[0][1]);
  const lines = itemLines(data.item_layout, data.market, item, 3, data.settings);
  const id = data.market.rows[item][0];
  console.log(JSON.stringify({
    ok: true,
    version: data.version,
    built_ms: data.built_ms,
    market_rows: data.market.rows.length,
    workbook_bytes: workbook.length,
    workbook_magic: Buffer.from(workbook.slice(0, 2)).toString("latin1"),
    item: id,
    item_lines: lines.flatMap((section) => section.lines.map((line) => [line.name, line.value])),
    chart_days: chartSeries(data.history, id).days.length,
    // Each list as the page shows it with no capital: must match the workbook's.
    lists: Object.fromEntries(Object.entries(data.lists).map(([name, list]) => {
      const shown = viewList(list, { limit: data.settings.list_rows,
                                     todayRows: data.settings.today_rows });
      return [name, { rows: shown.rows.map((row) => row.action), more: shown.more,
                      today: shown.today.map((row) => row.action), skipped: shown.todaySkipped }];
    })),
    without_quick_forge: data.without_quick_forge !== null,
  }));
} catch (error) {
  console.log(JSON.stringify({ ok: false, wrong_key: error instanceof WrongKey,
                               message: error.message }));
}
