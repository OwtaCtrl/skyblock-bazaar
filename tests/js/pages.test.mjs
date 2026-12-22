// Runs the real page script against a site that Python built (tests/test_website.py sets
// SITE_DIR and SITE_PASSWORD): logs in, opens every page and checks what they say.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { before, test } from "node:test";

import { format } from "../../skyblock/web/format.js";
import { fill, refresh } from "../../skyblock/web/live.js";
import { deriveKey, readData } from "../../skyblock/web/lock.js";
import { installBrowser } from "./fake_dom.mjs";

const folder = process.env.SITE_DIR;
const password = process.env.SITE_PASSWORD;
const skip = folder && password ? false : "needs SITE_DIR and SITE_PASSWORD (run tests/test_website.py)";
let browser;

// Text no page should ever show: signs of a missing field or a bad calculation.
function assertClean(text, where) {
  for (const bad of ["undefined", "NaN", "[object ", "Infinity", "couldn't be drawn"]) {
    assert.ok(!text.includes(bad), `${where} shows "${bad}"`);
  }
}

async function submitPassword(value) {
  browser.byId("password").value = value;
  const realInterval = globalThis.setInterval;
  globalThis.setInterval = () => 0;   // the header clock would keep Node running
  try {
    await browser.byId("login").dispatch("submit");
  } finally {
    globalThis.setInterval = realInterval;
  }
}

before(async () => {
  if (skip) return;
  browser = installBrowser(folder);
  await import("../../skyblock/web/app.js");
  await new Promise((resolve) => setTimeout(resolve, 10));   // the remembered-key check
});

test("a wrong password is refused and nothing is shown", { skip }, async () => {
  await submitPassword("not the password");
  assert.equal(browser.byId("login-message").textContent, "Wrong password.");
  assert.ok(!browser.body.classList.contains("unlocked"));
  assert.ok(browser.byId("login"), "the login form is still there");
});

test("the right password unlocks every page", { skip }, async () => {
  await submitPassword(password);
  assert.ok(browser.body.classList.contains("unlocked"), browser.byId("login-message")?.textContent);
  assert.deepEqual(browser.byId("tabs").querySelectorAll("a").map((link) => link.textContent),
                   ["Today", "Flip", "Make", "Item", "Market", "History", "About"]);
  assert.match(browser.byId("status").textContent, /^Prices from \d{4}-\d\d-\d\d \d\d:\d\d \(.+ ago\)$/);
  for (const page of ["today", "flip", "make", "item", "market", "history", "about"]) {
    browser.go(`#${page}`);
    const text = browser.page().textContent;
    assert.ok(text.length > 200, `${page} is nearly empty`);
    assertClean(text, page);
    const active = browser.byId("tabs").querySelectorAll(".active");
    assert.deepEqual(active.map((link) => link.dataset.page), [page]);
    for (const table of browser.page().querySelectorAll("table")) {
      const headers = table.querySelectorAll("thead th").length;
      if (!headers) continue;   // label-and-value tables, as on the Item page
      for (const row of table.querySelectorAll("tbody tr")) {
        assert.equal(row.querySelectorAll("td").length, headers, `${page}: a row and its headers differ`);
      }
    }
  }
});

test("list tables show each figure under its own heading", { skip }, async () => {
  const data = await readData(await deriveKey(password), readFileSync(join(folder, "data.bin")));
  const list = data.lists.active;
  browser.go("#flip");
  const table = browser.page().querySelector("table");
  assert.deepEqual(table.querySelectorAll("thead th").map((cell) => cell.textContent),
                   ["Action", ...list.columns.map((c) => c.header), "Warnings", "Reason"]);
  assert.ok(table.parent.classList.contains("tall"), "long lists keep their headings in view");
  const cells = table.querySelectorAll("tbody tr")[0].querySelectorAll("td").map((c) => c.textContent);
  const row = list.rows[0];
  assert.deepEqual(cells, [row.action, ...row.values.map((v, i) => format(v, list.columns[i].format)),
                           row.warnings, row.reason]);
  // The Forge list leads with each job's Forge time.
  const forge = data.lists.forge;
  browser.go("#make");
  const forgeTable = browser.page().querySelector("table");
  assert.deepEqual(forgeTable.querySelectorAll("thead th").map((cell) => cell.textContent),
                   ["Action", "Forge time", ...forge.columns.map((c) => c.header), "Warnings", "Reason"]);
  const forgeCells = forgeTable.querySelectorAll("tbody tr")[0].querySelectorAll("td").map((c) => c.textContent);
  assert.deepEqual(forgeCells.slice(0, 3), [forge.rows[0].action, forge.rows[0].lead,
                                            format(forge.rows[0].values[0], forge.columns[0].format)]);
  assert.match(forge.rows[0].lead, /^\d+ min$|^\d+\.\d h$|^\d+\.\d days$/);
});

test("Today has the lists, mayor, watched items and data ages", { skip }, () => {
  browser.go("#today");
  const text = browser.page().textContent;
  for (const heading of ["Top active flips", "Top patient flips", "Top forge", "Mayor",
                         "Watched items", "Data", "Bazaar prices"]) {
    assert.ok(text.includes(heading), `Today lacks ${heading}`);
  }
});

test("the stale warning shows only for old prices", { skip }, () => {
  const data = JSON.parse(readFileSync(join(folder, "expected.json"), "utf-8"));
  const old = Date.now() - data.snapshot_ms > 8 * 3600000;
  assert.equal(browser.byId("banner").hidden, !old);
  if (old) assert.match(browser.byId("banner").textContent, /^These prices are .+ old\./);
});

test("the Item page shows the figures and a chart for an item", { skip }, async () => {
  const expected = JSON.parse(readFileSync(join(folder, "expected.json"), "utf-8"));
  browser.go(`#item/${encodeURIComponent(expected.item_id)}`);
  const page = browser.page();
  const text = page.textContent;
  assert.ok(text.includes(expected.item_name), text.slice(0, 300));
  assert.ok(text.includes("Lowest sell offer") && text.includes("Buy orders needed"));
  assert.ok(text.includes("Cost to buy now") && text.includes("Click Refresh prices to see it"));
  assert.ok(!text.includes("on the website's Item page"), "the workbook's pointer here isn't shown");
  const chart = page.querySelector("svg");
  assert.ok(chart, "no chart");
  assert.equal(chart.querySelectorAll(".end-label").length, 2);
  await chart.dispatch("focus");
  assert.match(page.querySelector(".tooltip").textContent, /^\d{4}-\d\d-\d\d.*Lowest offer.*Highest order$/);
  await chart.dispatch("keydown", { key: "ArrowLeft" });
  assertClean(page.textContent, "item tooltip");
});

test("an unknown item says so", { skip }, () => {
  browser.go("#item/NOT_A_REAL_ITEM");
  assert.ok(browser.page().textContent.includes("No Bazaar item has that name or product ID"));
});

test("the Market page filters and sorts", { skip }, async () => {
  const expected = JSON.parse(readFileSync(join(folder, "expected.json"), "utf-8"));
  browser.go("#market");
  const page = browser.page();
  assert.ok(page.textContent.includes(`${format(expected.market_rows, "int")} items`));   // "." or ", showing…"
  const filter = page.querySelector("input");
  filter.value = expected.item_name.toLowerCase();
  await filter.dispatch("input");
  assert.ok(page.textContent.includes("1 item."), "filtering by name");
  filter.value = "";
  await filter.dispatch("input");
  const profit = page.querySelectorAll("th").find((cell) => cell.textContent === "Flip profit");
  await profit.click();
  const sorted = page.querySelectorAll("th").find((cell) => cell.textContent.startsWith("Flip profit"));
  assert.equal(sorted.textContent, "Flip profit ▼");
  assertClean(page.textContent, "sorted market");
});

test("detail columns open and close", { skip }, async () => {
  browser.go("#flip");
  const before = browser.page().querySelectorAll("th").length;
  const toggle = browser.page().querySelector("label").querySelector("input");
  toggle.checked = true;
  await toggle.dispatch("change");
  assert.ok(browser.page().querySelectorAll("th").length > before);
});

test("the workbook downloads decrypted", { skip }, async () => {
  const appended = [];
  const realAppend = browser.body.append.bind(browser.body);
  browser.body.append = (...nodes) => { appended.push(...nodes); realAppend(...nodes); };
  const realTimeout = globalThis.setTimeout;
  globalThis.setTimeout = () => 0;   // the link's clean-up a minute later
  try {
    await browser.byId("workbook").click();
  } finally {
    globalThis.setTimeout = realTimeout;
    browser.body.append = realAppend;
  }
  assert.ok(browser.byId("notice").hidden, browser.byId("notice").textContent);
  const link = appended.find((node) => node.tagName === "A");
  assert.match(link.getAttribute("download"), /^Skyblock-\d{4}-\d\d-\d\d-\d{4}\.xlsx$/);
  assert.ok(link.getAttribute("href").startsWith("blob:"));
  assert.ok(browser.fetched.includes("workbook.bin"));
});

// The capital box and the Quick Forge switch, used the way a person would.
async function setCapital(text) {
  const input = browser.byId("capital");
  input.value = text;
  await input.dispatch("input");
  await input.dispatch("change");
}

test("a capital leaves out rows it can't pay for and scales hourly figures", async () => {
  const expected = JSON.parse(readFileSync(join(folder, "expected.json"), "utf-8"));
  await setCapital("lots");
  assert.match(browser.byId("setup").textContent, /not an amount/);
  await setCapital(expected.small_capital);
  assert.match(browser.byId("setup").textContent, /2,000,000 coins/);
  browser.go("#flip");
  let page = browser.page();
  assert.match(page.textContent, /scaled down to what your capital can trade in an hour/);
  assert.ok(page.querySelectorAll(".capped").length > 0, "no figure is marked as scaled");
  assertClean(page.textContent, "flip with capital");
  browser.go("#make");
  page = browser.page();
  assert.match(page.textContent, /more than your capital and (is|are) left out/);
  assertClean(page.textContent, "make with capital");
  browser.go("#today");
  assertClean(browser.page().textContent, "today with capital");
  await setCapital("");
  assert.match(browser.byId("setup").textContent, /no limit/);
  browser.go("#flip");
  assert.ok(!browser.page().textContent.includes("your capital"));
});

test("the Quick Forge switch changes Forge times everywhere", async () => {
  const expected = JSON.parse(readFileSync(join(folder, "expected.json"), "utf-8"));
  const radios = browser.byId("setup").querySelectorAll("input")
    .filter((input) => input.attributes.type === "radio");
  const off = radios.find((input) => input.value === "off");
  const on = radios.find((input) => input.value === "on");
  assert.ok(on.checked && !off.checked);
  browser.go(`#item/${encodeURIComponent(expected.forge_item)}`);
  assert.ok(browser.page().textContent.includes(format(expected.forge_hours_on, "two")));
  off.checked = true;
  await off.dispatch("change");
  assert.ok(browser.page().textContent.includes(format(expected.forge_hours_off, "two")),
            "the Item page follows the switch");
  browser.go("#make");
  assert.match(browser.page().textContent, /Forge times are without Quick Forge\./);
  const data = await readData(await deriveKey(password), readFileSync(join(folder, "data.bin")));
  const slower = data.without_quick_forge.forge;
  const [, forgeTime, firstRank] = browser.page().querySelector("table").querySelectorAll("tbody tr")[0]
    .querySelectorAll("td").map((cell) => cell.textContent);
  assert.equal(forgeTime, slower.rows[0].lead, "Forge time follows the switch");
  assert.notEqual(forgeTime, data.lists.forge.rows.find((row) => row.action === slower.rows[0].action).lead);
  assert.equal(firstRank, format(slower.rows[0].values[0], slower.columns[0].format),
               "the Forge list follows the switch");
  browser.go("#today");
  assert.match(browser.page().textContent, /Quick Forge 0%/);
  on.checked = true;
  await on.dispatch("change");
  assert.match(browser.page().textContent, /Quick Forge 30%/);
});

test("material routes follow the Forge rows on show", async () => {
  const data = await readData(await deriveKey(password), readFileSync(join(folder, "data.bin")));
  const routesTable = () => browser.page().querySelectorAll("table")
    .find((table) => table.querySelector("th")?.textContent === "Forge recipe");
  browser.go("#make");
  assert.equal(routesTable().querySelectorAll("tbody tr").length, data.routes.rows.length);
  const most = Math.max(...data.lists.forge.rows.map((row) => row.min_capital));
  await setCapital(String(Math.floor(most) - 1));   // the dearest Forge job no longer fits
  browser.go("#make");
  const fewer = routesTable()?.querySelectorAll("tbody tr").length ?? 0;
  assert.ok(fewer < data.routes.rows.length, "routes of left-out Forge rows are gone");
  await setCapital("");
});

test("Refresh prices recalculates the flips and the Market from Hypixel", async () => {
  const expected = JSON.parse(readFileSync(join(folder, "expected.json"), "utf-8"));
  const data = await readData(await deriveKey(password), readFileSync(join(folder, "data.bin")));
  const fresh = refresh(data, JSON.parse(readFileSync(join(folder, "bazaar.json"), "utf-8")));
  const [before, after] = [data.lists.active.rows[0], fresh.lists.active.rows[0]];
  assert.equal(after.product_id, before.product_id, "the download keeps the top flip on top");
  assert.notEqual(after.reason, before.reason, "the download changes the top flip");
  const button = browser.byId("refresh");
  const label = button.textContent;
  const realTimeout = globalThis.setTimeout;
  const pauses = [];
  globalThis.setTimeout = (callback, ms) => { pauses.push({ callback, ms }); return 0; };
  try {
    browser.unreachable.add("https://api.hypixel.net/v2/skyblock/bazaar");
    await button.click();
    assert.ok(!browser.byId("notice").hidden);
    assert.match(browser.byId("notice").textContent, /Live prices couldn't be fetched: Failed to fetch/);
    assert.match(browser.byId("status").textContent, /^Prices from/);
    assert.deepEqual(pauses.map((pause) => pause.ms), [0], "a failed fetch can be retried at once");
    pauses.shift().callback();
    assert.equal(button.disabled, false);
    browser.unreachable.clear();
    await button.click();
    assert.deepEqual(pauses.map((pause) => pause.ms), [20000], "20 seconds between refreshes");
    assert.equal(button.disabled, true);
    pauses.shift().callback();
    assert.equal(button.disabled, false);
    assert.equal(button.textContent, label);
  } finally {
    globalThis.setTimeout = realTimeout;
  }
  assert.ok(browser.byId("notice").hidden, browser.byId("notice").textContent);
  assert.match(browser.byId("status").textContent, /^Live flip prices from .+; the rest from /);
  browser.go(`#item/${encodeURIComponent(expected.item_id)}`);
  assert.ok(browser.page().textContent.includes(format(expected.live_bid, "one")),
            "the Item page shows the new top buy order");
  const quantity = Number(localStorage.getItem("quantity") || "1");
  const taken = fill(fresh.books.get(expected.item_id).asks, quantity);
  assert.ok(taken.complete);
  assert.ok(browser.page().textContent.includes(`${format(taken.coins, "int")}From the live sell offers`),
            "the Item page shows the cost to buy now");
  browser.go("#flip");
  assert.match(browser.page().textContent, /Flips use live prices from/);
  assert.ok(browser.page().textContent.includes(after.reason), "the Flip page shows the live flips");
  assert.ok(!browser.page().textContent.includes(before.reason), "and not the run's");
  assertClean(browser.page().textContent, "live flips");
  browser.go("#market");
  assert.match(browser.page().textContent, /live from/);
  assertClean(browser.page().textContent, "live market");
  browser.go("#today");
  assertClean(browser.page().textContent, "live today");
});
