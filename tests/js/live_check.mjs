// Recalculates a Python-built site's flips and Market from bazaar.json in the site folder, with
// the page's own code, and prints the result as JSON. tests/test_website.py compares it with
// what Python built from the same Bazaar data: the shared live-refresh cases.
// Usage: node tests/js/live_check.mjs SITE_FOLDER PASSWORD

import { readFile } from "node:fs/promises";
import { join } from "node:path";

import { fill, refresh } from "../../skyblock/web/live.js";
import { deriveKey, readData } from "../../skyblock/web/lock.js";

const [folder, password] = process.argv.slice(2);
const data = await readData(await deriveKey(password), await readFile(join(folder, "data.bin")));
const live = refresh(data, JSON.parse(await readFile(join(folder, "bazaar.json"), "utf-8")));
const QUANTITIES = [1, 16, 100000];   // the Item page's cost to buy now, at a few quantities
const fills = Object.fromEntries([...live.books].map(([id, book]) => [id, QUANTITIES.map((quantity) => {
  const taken = fill(book.asks, quantity);
  return [taken.units, taken.coins, taken.worst, taken.complete];
})]));
console.log(JSON.stringify({
  fills,
  snapshot_ms: live.snapshot_ms, market: live.market.rows, active: live.lists.active.rows,
  patient: live.lists.patient.rows, missing: live.missing, unknown: live.unknown,
  skipped: live.skipped,
}));
