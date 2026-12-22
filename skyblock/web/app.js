// The website: unlock data.bin with the password, then draw the pages from it.
// Every figure comes from data.bin, which skyblock/website.py writes. Text from the data
// is only ever inserted as text (never as HTML).

import { deriveKey, openSealed, readData, WrongKey } from "./lock.js";
import { age, compact, format, isNumeric, localTime, parseCoins } from "./format.js";
import { chartSeries, columnIndex, findProduct, itemLines } from "./item.js";
import { viewList } from "./lists.js";
import { BAZAAR_URL, refresh } from "./live.js";

const DATA_VERSION = 4;
const REFRESH_PAUSE_MS = 20000;   // between live refreshes, to go easy on Hypixel's API
const STALE_HOURS = 8;
const MARKET_LIMIT = 500;
const HISTORY_LIMIT = 1000;
const PAGES = [["today", "Today"], ["flip", "Flip"], ["make", "Make"], ["item", "Item"],
               ["market", "Market"], ["history", "History"], ["about", "About"]];
const MARKET_DEFAULT_COLUMNS = ["Name", "Lowest offer", "Highest order", "Flip profit",
  "Flip return", "Instant buys/h", "Instant sells/h", "Offers within 1%", "Orders within 1%",
  "vs 7-day", "Usual daily move", "Warnings"];
const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

let key = null;
let data = null;
let shownPage = null;
const view = { marketFilter: "", marketSort: null, marketDescending: true, historyFilter: "",
               details: {} };

// The two choices kept in this browser: capital (coins, or null for no limit) and Quick Forge.
const storedCapital = parseCoins(localStorage.getItem("capital"));
const choices = { capital: Number.isNaN(storedCapital) ? null : storedCapital,
                  quickForge: localStorage.getItem("quick-forge") !== "off" };
let switchedMarket = null;   // {base, table}: a Market table with the Quick Forge switch applied
let live = null;             // the latest live refresh (web/live.js), until the page reloads

// Building elements ------------------------------------------------------------------------

function add(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") node.className = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "value" || name === "checked") node[name] = value;
    else node.setAttribute(name, value === true ? "" : String(value));
  }
  return add(node, children);
}

const SVG_NS = "http://www.w3.org/2000/svg";

function svg(tag, attributes = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value !== null && value !== undefined) node.setAttribute(name, String(value));
  }
  return add(node, children);
}

const note = (text) => el("p", { class: "note" }, text);
const count = (n) => n.toLocaleString("en-US");
const plural = (n, word) => `${count(n)} ${word}${n === 1 ? "" : "s"}`;
const itemLink = (target, text) => el("a", { href: `#item/${encodeURIComponent(target)}` }, text);

function section(title, ...children) {
  return el("section", {}, el("h2", {}, title), children);
}

function headerCell(column) {
  return el("th", { title: column.meaning || null, class: isNumeric(column.format) ? "num" : null },
            column.header);
}

function valueCell(value, kind) {
  return el("td", { class: isNumeric(kind) ? "num" : null }, format(value, kind));
}

// A plain table. `link(row)` makes the first cell a link to that item page.
function dataTable(columns, rows, link = null) {
  return el("div", { class: "scroll tall" }, el("table", {},
    el("thead", {}, el("tr", {}, columns.map(headerCell))),
    el("tbody", {}, rows.map((row) => el("tr", {}, row.map((value, index) =>
      index === 0 && link
        ? el("td", {}, itemLink(link(row), format(value, columns[0].format)))
        : valueCell(value, columns[index].format)))))));
}

// Unlocking --------------------------------------------------------------------------------

function keyStore(mode, action) {
  return new Promise((resolve, reject) => {
    const opening = indexedDB.open("skyblock-bazaar", 1);
    opening.onupgradeneeded = () => opening.result.createObjectStore("keys");
    opening.onerror = () => reject(opening.error);
    opening.onsuccess = () => {
      const db = opening.result;
      const transaction = db.transaction("keys", mode);
      const request = action(transaction.objectStore("keys"));
      transaction.oncomplete = () => { db.close(); resolve(request.result); };
      transaction.onerror = () => { db.close(); reject(transaction.error); };
    };
  });
}

const rememberedKey = () => keyStore("readonly", (store) => store.get("site"));
const rememberKey = (value) => keyStore("readwrite", (store) => store.put(value, "site"));
const forgetKey = () => keyStore("readwrite", (store) => store.delete("site"));

async function fetchBytes(name) {
  const response = await fetch(name, { cache: "no-cache" });
  if (!response.ok) throw new Error(`Couldn't load ${name} (HTTP ${response.status}).`);
  return new Uint8Array(await response.arrayBuffer());
}

function loginMessage(text) {
  document.getElementById("login-message").textContent = text;
}

async function unlock(candidate) {
  const loaded = await readData(candidate, await fetchBytes("data.bin"));
  if (loaded.version !== DATA_VERSION) {
    throw new Error("The page and its data don't match. Reload the page.");
  }
  key = candidate;
  data = loaded;
  document.getElementById("password").value = "";
  document.body.classList.add("unlocked");
  document.getElementById("tabs").replaceChildren(
    ...PAGES.map(([id, label]) => el("a", { href: `#${id}`, "data-page": id }, label)));
  showStatus();
  setInterval(showStatus, 60000);
  showSetup();
  render();
}

async function login(event) {
  event.preventDefault();
  // Read the form first: unlocking replaces it with the pages.
  const button = event.submitter || document.querySelector("#login button");
  const password = document.getElementById("password").value;
  const remember = document.getElementById("remember").checked;
  button.disabled = true;
  loginMessage("Unlocking…");
  let candidate;
  try {
    candidate = await deriveKey(password);
    await unlock(candidate);
  } catch (error) {
    loginMessage(error instanceof WrongKey ? "Wrong password." : error.message);
    return;
  } finally {
    button.disabled = false;
  }
  if (remember) await rememberKey(candidate).catch(() => {});
}

async function lock() {
  await forgetKey().catch(() => {});
  location.hash = "";
  location.reload();
}

function notice(text) {
  const bar = document.getElementById("notice");
  bar.replaceChildren(text, " ", el("button", { type: "button", onclick: () => { bar.hidden = true; } },
                                     "Dismiss"));
  bar.hidden = false;
}

async function downloadWorkbook(event) {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const plain = await openSealed(key, await fetchBytes("workbook.bin"));
    const url = URL.createObjectURL(new Blob([plain], { type: XLSX }));
    const stamp = localTime(data.built_ms).replace(" ", "-").replace(":", "");
    const link = el("a", { href: url, download: `Skyblock-${stamp}.xlsx` });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) {
    notice(`The workbook couldn't be downloaded: ${error.message}`);
  } finally {
    button.disabled = false;
  }
}

// Header and routing -----------------------------------------------------------------------

function showStatus() {
  const snapshot = data.snapshot_ms;
  document.getElementById("status").textContent = live
    ? `Live flip prices from ${localTime(live.snapshot_ms)} (${age(live.snapshot_ms)} ago); ` +
      `the rest from ${localTime(snapshot)}`
    : `Prices from ${localTime(snapshot)} (${age(snapshot)} ago)`;
  const banner = document.getElementById("banner");
  const hours = (Date.now() - snapshot) / 3600000;
  banner.hidden = !(hours > STALE_HOURS);
  banner.textContent = banner.hidden ? "" :
    `These prices are ${age(snapshot)} old. The collector normally runs every 6 hours, so a run ` +
    `has probably failed: see the Actions tab of the repository on GitHub.`;
}

function route() {
  const [page, ...rest] = location.hash.slice(1).split("/");
  let target = rest.length ? rest.join("/") : null;
  try {
    target = target === null ? null : decodeURIComponent(target);
  } catch {
    // A hand-typed address with a stray % is looked up as typed.
  }
  return { page: PAGES.some(([id]) => id === page) ? page : "today", target };
}

function render() {
  if (!data) return;
  const { page, target } = route();
  for (const link of document.querySelectorAll("#tabs a")) {
    link.classList.toggle("active", link.dataset.page === page);
  }
  const label = PAGES.find(([id]) => id === page)[1];
  document.title = `${label} · SkyBlock Bazaar`;
  const main = document.getElementById("page");
  try {
    main.replaceChildren(...RENDER[page](target));
  } catch (error) {
    // A bug on one page shouldn't blank the site; say what broke instead.
    main.replaceChildren(el("h1", {}, label),
                         note(`This page couldn't be drawn: ${error.message}. The other pages ` +
                              `may still work.`));
    console.error(error);
  }
  if (page !== shownPage) window.scrollTo(0, 0);
  shownPage = page;
}

// Capital and Quick Forge ------------------------------------------------------------------

const withoutQuickForge = () => Boolean(data.without_quick_forge) && !choices.quickForge;

function listData(name) {
  if (live && live.lists[name]) return live.lists[name];
  return name === "forge" && withoutQuickForge() ? data.without_quick_forge.forge : data.lists[name];
}

function listView(name) {
  return viewList(listData(name), { capital: choices.capital, limit: data.settings.list_rows,
                                    todayRows: data.settings.today_rows,
                                    forgeSlots: data.settings.forge_slots });
}

function mayorData() {
  return withoutQuickForge() ? data.without_quick_forge.mayor : data.mayor;
}

// The Market table with the Forge hours that match the Quick Forge switch.
// The Market table: live prices after a refresh, with Forge hours matching the switch.
function currentMarket() {
  const base = live ? live.market : data.market;
  if (!withoutQuickForge()) return base;
  if (switchedMarket?.base !== base) {
    const column = columnIndex(base);
    const hours = data.without_quick_forge.forge_hours;
    switchedMarket = { base, table: { columns: base.columns, rows: base.rows.map((row) => {
      const copy = row.slice();
      copy[column["Forge hours"]] = hours[row[column["Product ID"]]] ?? null;
      return copy;
    }) } };
  }
  return switchedMarket.table;
}

// Fetches the Bazaar from Hypixel and recalculates the flips and the Market with it.
async function refreshPrices(event) {
  const button = event.currentTarget;
  button.disabled = true;
  const label = button.textContent;
  button.textContent = "Refreshing…";
  let pause = 0;
  try {
    const response = await fetch(BAZAAR_URL, { cache: "no-store", credentials: "omit" });
    if (!response.ok) throw new Error(`Hypixel answered HTTP ${response.status}`);
    live = refresh(data, await response.json());
    pause = REFRESH_PAUSE_MS;
    document.getElementById("notice").hidden = true;
    showStatus();
    render();
  } catch (error) {
    notice(`Live prices couldn't be fetched: ${error.message}. The page still shows the run's ` +
           `prices.`);
  } finally {
    button.textContent = label;
    setTimeout(() => { button.disabled = false; }, pause);
  }
}

function liveNote() {
  if (!live) return "";
  const parts = [`Flips use live prices from ${localTime(live.snapshot_ms)}.`];
  if (live.missing) parts.push(`${plural(live.missing, "item")} missing from that download ` +
                               `keep the run's prices.`);
  if (live.unknown) parts.push(`${plural(live.unknown, "new item")} will appear after the next run.`);
  return parts.join(" ");
}

function showSetup() {
  const input = el("input", { type: "text", id: "capital", size: 12, autocomplete: "off",
                              placeholder: "no limit", value: localStorage.getItem("capital") || "",
                              title: "Coins you can tie up, such as 1.5b, 250m or 40k. Leave it " +
                                     "blank for no limit." });
  const reading = el("span", { class: "reading" });
  function describe() {
    const amount = parseCoins(input.value);
    reading.textContent = amount === null ? "no limit"
      : Number.isNaN(amount) ? "not an amount: write it like 1.5b, 250m or 40k"
      : `${format(amount, "int")} coins`;
    reading.classList.toggle("bad", Number.isNaN(amount));
    return amount;
  }
  describe();
  input.addEventListener("input", describe);
  input.addEventListener("change", () => {
    const amount = describe();
    if (Number.isNaN(amount)) return;
    choices.capital = amount;
    localStorage.setItem("capital", input.value.trim());
    render();
  });
  const parts = [el("label", {}, "Capital ", input), reading];
  if (data.without_quick_forge) {
    const option = (on, label) => el("label", { class: "choice" },
      el("input", { type: "radio", name: "quick-forge", value: on ? "on" : "off",
                    checked: choices.quickForge === on, onchange: () => {
                      choices.quickForge = on;
                      localStorage.setItem("quick-forge", on ? "on" : "off");
                      render();
                    } }), ` ${label}`);
    parts.push(el("span", { class: "group", title: "Forge times with or without the Heart of " +
                                                   "the Mountain's Quick Forge" }, "Quick Forge ",
                  option(true, `${Math.round(data.settings.quick_forge * 100)}%`),
                  option(false, "off")));
  }
  parts.push(el("span", { class: "reading" }, "Saved in this browser only."));
  document.getElementById("setup").replaceChildren(...parts);
}

// Notes for a list cut by capital, or "" when nothing changed.
function capitalNote(shown) {
  if (choices.capital === null) return "";
  const notes = [];
  if (shown.hidden) {
    notes.push(`${plural(shown.hidden, "row")} ${shown.hidden === 1 ? "needs" : "need"} more ` +
               `than your capital and ${shown.hidden === 1 ? "is" : "are"} left out.`);
  }
  if (shown.capped) notes.push("Figures in italics are scaled down to what your capital can " +
                               "trade in an hour.");
  return notes.join(" ");
}

function quickForgeNote(name) {
  if (name !== "forge" || !data.without_quick_forge) return "";
  return withoutQuickForge() ? "Forge times are without Quick Forge."
    : `Forge times include Quick Forge at ${Math.round(data.settings.quick_forge * 100)}%.`;
}

// Lists (Flip, Make and Today) -------------------------------------------------------------

function listTable(list, rows, { reason = true, details = false } = {}) {
  const extra = details ? list.detail_columns : [];
  return el("div", { class: "scroll tall" }, el("table", { class: "list" },
    el("thead", {}, el("tr", {},
      el("th", {}, "Action"), list.lead ? headerCell(list.lead) : null, list.columns.map(headerCell),
      el("th", { title: "Market warnings for the item, such as spikes or a thin top." }, "Warnings"),
      reason ? el("th", { title: "What to do, in a sentence." }, "Reason") : null,
      extra.map(headerCell))),
    el("tbody", {}, rows.map((row) => el("tr", { class: row.highlight ? "highlight" : null },
      el("td", { class: "action" }, itemLink(row.product_id, row.action)),
      list.lead ? el("td", { class: "lead" }, row.lead ?? "") : null,
      row.values.map((value, index) => {
        const cell = valueCell(value, list.columns[index].format);
        if (index === 0 && row.capped) {
          cell.classList.add("capped");
          cell.setAttribute("title", `Scaled to your capital. Without the limit: ` +
                                     `${format(row.uncapped, list.columns[0].format)}`);
        }
        return cell;
      }),
      el("td", { class: "warnings" }, [row.warnings, row.note].filter(Boolean).join(" ")),
      reason ? el("td", { class: "reason" }, row.reason) : null,
      extra.map((column, index) => valueCell(row.details[index], column.format)))))));
}

function listSection(listKey, extraNote = null) {
  const list = listData(listKey);
  const shown = listView(listKey);
  const highlighted = shown.rows.some((row) => row.highlight);
  const details = Boolean(view.details[listKey]);
  const toggle = list.detail_columns.length ? el("label", { class: "toggle" },
    el("input", { type: "checkbox", checked: details, onchange: (event) => {
      view.details[listKey] = event.target.checked;
      node.replaceWith(listSection(listKey, extraNote));
    } }), " Detail columns") : null;
  const node = el("section", {},
    el("h2", {}, list.title, toggle),
    note([list.note, quickForgeNote(listKey), extraNote, highlighted ? data.highlight_note : null,
          capitalNote(shown)].filter(Boolean).join(" ")),
    shown.rows.length ? listTable(list, shown.rows, { details }) : note("Nothing qualifies today."),
    shown.more ? note(`${count(shown.more)} more not shown. Raise list_rows in settings.toml to ` +
                      `see them.`) : null);
  return node;
}

// Pages ------------------------------------------------------------------------------------

function todayPage() {
  const parts = [el("h1", {}, "Today")];
  if (data.warnings.length) {
    parts.push(el("section", { class: "warning-box" }, el("h2", {}, "Warnings"),
                  el("ul", {}, data.warnings.map((warning) => el("li", {}, warning)))));
  }
  if (live) parts.push(note(liveNote()));
  if (data.settings.today_rows) {
    const lists = ["active", "patient", "forge", "craft"]
      .map((name) => [name, listData(name), listView(name)]);
    if (lists.some(([, , shown]) => shown.today.some((row) => row.highlight))) {
      parts.push(note(data.highlight_note));
    }
    for (const [name, list, shown] of lists) {
      const where = name === "active" || name === "patient" ? "Flip" : "Make";
      const skipped = shown.todaySkipped ? `${plural(shown.todaySkipped, "higher-ranked row")} with ` +
        `doubtful prices ${shown.todaySkipped === 1 ? "is" : "are"} only on the ${where} page.` : "";
      const notes = [skipped, quickForgeNote(name), capitalNote(shown)].filter(Boolean).join(" ");
      parts.push(el("section", {},
        el("h2", {}, `Top ${list.title.toLowerCase()}`, " ",
           el("a", { href: `#${where.toLowerCase()}`, class: "more" }, `full list on ${where}`)),
        notes ? note(notes) : null,
        shown.today.length ? listTable(list, shown.today, { reason: false })
                           : note("Nothing qualifies today.")));
    }
  }
  parts.push(mayorSection());
  parts.push(section("Watched items",
    data.watched.rows.length ? dataTable(data.watched.columns, data.watched.rows, (row) => row[0])
                             : note("No watched items are on the Bazaar.")));
  parts.push(section("Data",
    dataTable([{ header: "Source" }, { header: "Fetched" }, { header: "Age" }],
              data.freshness.map((row) => [row.source, localTime(row.fetched_ms),
                                           row.fetched_ms ? age(row.fetched_ms) : ""])),
    note(`Site built ${localTime(data.built_ms)}. Times are your computer's local time.`)));
  return parts;
}

function clock(hours) {
  const minutes = Math.round(hours * 60);
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;
}

function mayorSection() {
  const mayor = mayorData();
  if (!mayor) return section("Mayor", note("No mayor data yet."));
  const percent = (fraction) => `${Math.round(fraction * 100)}%`;
  return section("Mayor",
    el("p", {}, mayor.name + (mayor.minister ? `, minister ${mayor.minister}` : "")),
    el("ul", { class: "perks" }, mayor.perks.map((perk) =>
      el("li", {}, el("b", {}, perk.name), ` (${perk.holder}): ${perk.description}`))),
    el("p", {}, `Forge times now: ${Number(mayor.factor.toPrecision(3))} of base (Quick Forge ` +
                `${percent(mayor.quick_forge)}, mayor ${percent(mayor.reduction)}). A Perfect ` +
                `gemstone takes ${clock(mayor.perfect_hours)}.`),
    mayor.election.length ? el("p", {}, `An election is running: ${mayor.election.join(", ")}.`)
                          : null);
}

function flipPage() {
  return [el("h1", {}, "Flip"),
          note("Buy with a buy order at #1 and sell with a sell offer at #1. Every time is a best " +
               "case. Hover over a column heading for what it means. " + liveNote()),
          listSection("active"), listSection("patient")];
}

function makePage() {
  // Routes for the Forge rows on show, in their order.
  const order = new Map(listView("forge").rows.map((row, index) => [row.product_id, index]));
  const routes = data.routes.rows.filter((route) => order.has(route.product_id))
    .sort((a, b) => order.get(a.product_id) - order.get(b.product_id))
    .map((route) => route.values);
  const books = data.books_left_out ? `${count(data.books_left_out)} book combinations are left ` +
    `out because their target level's anvil cost jumps, which usually means it only drops.` : null;
  return [el("h1", {}, "Make"),
          note("Forge recipes and crafts, priced on the Bazaar. Every time is a best case."),
          listSection("forge"),
          section("Material routes", note(data.routes.note),
                  routes.length ? dataTable(data.routes.columns, routes)
                                : note("No Forge recipes are listed.")),
          listSection("craft", books),
          section("Forge recipes that can't be priced",
                  note("Listed so they stay visible. Auction House items are out of scope."),
                  dataTable([{ header: "Recipe" }, { header: "Reason" }, { header: "Inputs" }],
                            data.unpriced.map((row) => [row.recipe, row.reason, row.inputs])))];
}

function itemPage(target) {
  const market = currentMarket();
  const column = columnIndex(market);
  const name = (index) => market.rows[index][column["Name"]];
  const productId = (index) => market.rows[index][column["Product ID"]];
  const start = target ?? localStorage.getItem("item") ?? data.default_item ?? "";
  const found = findProduct(market, start);
  const search = el("input", { type: "search", list: "item-names", size: 40, autocomplete: "off",
                               placeholder: "Item name or product ID",
                               value: found >= 0 ? name(found) : start });
  const quantity = el("input", { type: "number", min: 1, step: 1,
                                 value: localStorage.getItem("quantity") || "1" });
  const body = el("div", { class: "item-body" });

  function show(quiet = false) {
    const typed = search.value.trim();
    const index = findProduct(market, typed);
    const amount = Number(quantity.value);
    if (quiet && index < 0) return;
    if (!typed) return body.replaceChildren(note("Type an item name or product ID."));
    if (index < 0) {
      return body.replaceChildren(note("No Bazaar item has that name or product ID. Names must " +
                                       "match the Market page; capitals don't matter."));
    }
    if (!(amount > 0)) return body.replaceChildren(note("Quantity should be a number above 0."));
    localStorage.setItem("item", productId(index));
    localStorage.setItem("quantity", String(amount));
    history.replaceState(null, "", `#item/${encodeURIComponent(productId(index))}`);
    const sections = itemLines(data.item_layout, market, index, amount, data.settings,
                               { live, book: live?.books.get(productId(index)) ?? null });
    body.replaceChildren(
      el("h2", {}, name(index), " ", el("span", { class: "product-id" }, productId(index))),
      el("div", { class: "cards" }, sections.map((part) => el("section", { class: "card" },
        el("h3", {}, part.title),
        el("table", { class: "lines" }, el("tbody", {}, part.lines.map((line) => el("tr", {},
          el("th", {}, line.label),
          el("td", { class: typeof line.value === "number" ? "num" : null },
             format(line.value, line.format)),
          el("td", { class: "note" }, line.note || "")))))))),
      chartSection(productId(index), name(index)));
  }

  search.addEventListener("input", () => show(true));
  search.addEventListener("change", () => show());
  quantity.addEventListener("input", () => show(true));
  quantity.addEventListener("change", () => show());
  show();
  return [el("h1", {}, "Item"),
          el("div", { class: "controls" },
             el("label", {}, "Item ", search), el("label", {}, "Quantity ", quantity)),
          el("datalist", { id: "item-names" },
             market.rows.map((row) => el("option", { value: row[column["Name"]] }))),
          body];
}

function chartSection(id, name) {
  const series = chartSeries(data.history, id);
  const title = `Daily median prices, last ${series.days.length} days (UTC)`;
  if (![...series.offer, ...series.order].some((value) => value !== null)) {
    return section(title, note("No daily history for this item yet."));
  }
  const rows = series.days.map((day, index) => [day, series.offer[index], series.order[index]])
    .filter((row) => row[1] !== null || row[2] !== null).reverse();
  return el("section", { class: "chart-section" },
    el("h2", {}, title),
    el("div", { class: "legend" },
       el("span", { class: "key offer" }, "Lowest offer"),
       el("span", { class: "key order" }, "Highest order")),
    lineChart(series, name),
    el("details", {}, el("summary", {}, "Show as a table"),
       dataTable([{ header: "Date" }, { header: "Lowest offer", format: "one" },
                  { header: "Highest order", format: "one" }], rows)));
}

function niceTicks(low, high, wanted = 4) {
  const raw = (high - low) / wanted;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw);
  const ticks = [];
  for (let value = Math.ceil(low / step) * step; value <= high + step * 1e-9; value += step) {
    ticks.push(value);
  }
  return ticks;
}

function lineChart(series, name) {
  const width = 860, height = 300;
  const left = 64, right = 70, top = 16, bottom = 30;
  const values = [...series.offer, ...series.order].filter((value) => value !== null);
  let low = Math.min(...values), high = Math.max(...values);
  const pad = (high - low) * 0.1 || Math.abs(high) * 0.05 || 1;
  low = Math.max(0, low - pad);
  high += pad;
  const last = Math.max(1, series.days.length - 1);
  const x = (index) => left + (index * (width - left - right)) / last;
  const y = (value) => top + ((high - value) * (height - top - bottom)) / (high - low);

  const grid = niceTicks(low, high).map((tick) => svg("g", {},
    svg("line", { class: "grid", x1: left, x2: width - right, y1: y(tick), y2: y(tick) }),
    svg("text", { class: "axis", x: left - 8, y: y(tick) + 4, "text-anchor": "end" },
        compact(tick))));
  const labelEvery = Math.max(1, Math.ceil(series.days.length / 6));
  const days = series.days.map((day, index) =>
    index % labelEvery === 0 || index === series.days.length - 1
      ? svg("text", { class: "axis", x: x(index), y: height - 8, "text-anchor": "middle" },
            day.slice(5))
      : null);

  function line(points, kind) {
    let path = "";
    const dots = [];
    points.forEach((value, index) => {
      if (value === null) return;
      const joined = index > 0 && points[index - 1] !== null;
      path += `${joined ? "L" : "M"}${x(index).toFixed(1)},${y(value).toFixed(1)}`;
      const alone = !joined && (index === points.length - 1 || points[index + 1] === null);
      if (alone) dots.push(svg("circle", { class: `dot ${kind}`, cx: x(index), cy: y(value), r: 4 }));
    });
    return [svg("path", { class: `line ${kind}`, d: path }), dots];
  }

  // Direct labels at each line's last point, nudged apart if they would overlap.
  const ends = [["offer", "Offer"], ["order", "Order"]].map(([kind, label]) => {
    const points = series[kind];
    const index = points.findLastIndex((value) => value !== null);
    return index < 0 ? null : { kind, label, index, y: y(points[index]) };
  }).filter(Boolean);
  if (ends.length === 2 && Math.abs(ends[0].y - ends[1].y) < 14) {
    const middle = (ends[0].y + ends[1].y) / 2;
    const [upper, lower] = ends[0].y <= ends[1].y ? ends : [ends[1], ends[0]];
    upper.y = middle - 7;
    lower.y = middle + 7;
  }
  const labels = ends.map((end) => svg("text", { class: "end-label", x: x(end.index) + 8,
                                                 y: end.y + 4 }, end.label));

  const cross = svg("line", { class: "crosshair", y1: top, y2: height - bottom, visibility: "hidden" });
  const tip = el("div", { class: "tooltip", hidden: true });
  const chart = svg("svg", { viewBox: `0 0 ${width} ${height}`, class: "line-chart", tabindex: 0,
                             role: "img",
                             "aria-label": `Daily median lowest offer and highest order for ${name}` },
    grid, days, line(series.order, "order"), line(series.offer, "offer"), labels, cross);
  const holder = el("div", { class: "chart" }, chart, tip);

  let focus = null;
  function point(index) {
    focus = Math.max(0, Math.min(series.days.length - 1, index));
    cross.setAttribute("x1", x(focus));
    cross.setAttribute("x2", x(focus));
    cross.setAttribute("visibility", "visible");
    const row = (kind, label) => el("div", { class: "tip-row" },
      el("span", { class: `key ${kind}` }),
      el("strong", {}, series[kind][focus] === null ? "no data" : format(series[kind][focus], "one")),
      " ", label);
    tip.replaceChildren(el("div", { class: "tip-day" }, series.days[focus]),
                        row("offer", "Lowest offer"), row("order", "Highest order"));
    tip.hidden = false;
    const box = chart.getBoundingClientRect();
    const across = (x(focus) / width) * box.width;
    tip.style.left = `${across + 12}px`;
    if (across > box.width * 0.6) tip.style.left = `${across - tip.offsetWidth - 12}px`;
    tip.style.top = `${top}px`;
  }
  function hide() {
    cross.setAttribute("visibility", "hidden");
    tip.hidden = true;
  }
  chart.addEventListener("pointermove", (event) => {
    const box = chart.getBoundingClientRect();
    const across = ((event.clientX - box.left) / box.width) * width;
    point(Math.round(((across - left) / (width - left - right)) * last));
  });
  chart.addEventListener("pointerleave", hide);
  chart.addEventListener("blur", hide);
  chart.addEventListener("focus", () => point(focus ?? series.days.length - 1));
  chart.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") point((focus ?? 0) - 1);
    else if (event.key === "ArrowRight") point((focus ?? 0) + 1);
    else return;
    event.preventDefault();
  });
  return holder;
}

function marketPage() {
  const market = currentMarket();
  const column = columnIndex(market);
  let stored = null;
  try {
    stored = JSON.parse(localStorage.getItem("market-columns"));
  } catch {
    // A damaged choice falls back to the default columns.
  }
  if (!Array.isArray(stored)) stored = null;
  const known = new Set(market.columns.map((c) => c.header));
  let visible = new Set((stored || MARKET_DEFAULT_COLUMNS).filter((header) => known.has(header)));
  const filter = el("input", { type: "search", size: 40, value: view.marketFilter,
                               placeholder: "Filter by name, product ID or warning" });
  const summary = note("");
  const holder = el("div");

  function draw() {
    const words = view.marketFilter.trim().toLowerCase();
    const searched = [column["Name"], column["Product ID"], column["Warnings"]];
    let indices = market.rows.map((_, index) => index).filter((index) => !words ||
      searched.some((at) => String(market.rows[index][at] ?? "").toLowerCase().includes(words)));
    if (view.marketSort !== null) {
      const at = column[view.marketSort];
      const sign = view.marketDescending ? -1 : 1;
      indices.sort((a, b) => {
        const left = market.rows[a][at], right = market.rows[b][at];
        const leftBlank = left === null || left === "", rightBlank = right === null || right === "";
        if (leftBlank || rightBlank) return leftBlank - rightBlank;   // blanks last either way
        return sign * (typeof left === "number" ? left - right
                                                : String(left).localeCompare(String(right)));
      });
    }
    summary.textContent = plural(indices.length, "item") + (indices.length > MARKET_LIMIT
      ? `, showing the first ${count(MARKET_LIMIT)}. Filter to narrow them down.` : ".");
    const shown = market.columns.filter((c) => visible.has(c.header));
    holder.replaceChildren(el("div", { class: "scroll tall" }, el("table", {},
      el("thead", {}, el("tr", {}, shown.map((c) => {
        const cell = headerCell(c);
        cell.classList.add("sortable");
        if (view.marketSort === c.header) cell.append(view.marketDescending ? " ▼" : " ▲");
        cell.addEventListener("click", () => {
          if (view.marketSort === c.header) view.marketDescending = !view.marketDescending;
          else { view.marketSort = c.header; view.marketDescending = isNumeric(c.format); }
          draw();
        });
        return cell;
      }))),
      el("tbody", {}, indices.slice(0, MARKET_LIMIT).map((index) => {
        const row = market.rows[index];
        return el("tr", {}, shown.map((c) => c.header === "Name"
          ? el("td", {}, itemLink(row[column["Product ID"]], row[column["Name"]]))
          : valueCell(row[column[c.header]], c.format)));
      })))));
  }

  const picker = el("details", { class: "columns" }, el("summary", {}, "Columns"),
    el("div", { class: "column-list" }, market.columns.map((c) => el("label", { title: c.meaning },
      el("input", { type: "checkbox", checked: visible.has(c.header), onchange: (event) => {
        if (event.target.checked) visible.add(c.header);
        else visible.delete(c.header);
        localStorage.setItem("market-columns", JSON.stringify([...visible]));
        draw();
      } }), ` ${c.header}`))),
    el("button", { type: "button", onclick: () => {
      localStorage.removeItem("market-columns");
      render();
    } }, "Reset columns"));
  filter.addEventListener("input", () => { view.marketFilter = filter.value; draw(); });
  draw();
  return [el("h1", {}, "Market"),
          note("Every Bazaar product. Click a heading to sort; hover over it for what it means." +
               (live ? ` Prices, flow and competition are live from ${localTime(live.snapshot_ms)}.`
                     : "")),
          el("div", { class: "controls" }, filter, picker), summary, holder];
}

function historyPage() {
  const market = currentMarket();
  const column = columnIndex(market);
  const names = new Map(market.rows.map((row) => [row[column["Product ID"]], row[column["Name"]]]));
  const watched = new Set(data.watched.rows.map((row) => row[0]));
  const filter = el("input", { type: "search", size: 40, value: view.historyFilter,
                               placeholder: "Filter by name or product ID" });
  const summary = note("");
  const holder = el("div");
  const columns = [{ header: "Name" }, { header: "Date" }, { header: "Offer", format: "one" },
                   { header: "Order", format: "one" }, { header: "Midpoint", format: "one" },
                   { header: "Quotes", format: "int" }];

  function draw() {
    const words = view.historyFilter.trim().toLowerCase();
    const ids = Object.keys(data.history.items).filter((id) => {
      const name = names.get(id) ?? id;
      return words ? name.toLowerCase().includes(words) || id.toLowerCase().includes(words)
                   : watched.has(name);
    }).sort((a, b) => (names.get(a) ?? a).localeCompare(names.get(b) ?? b));
    const rows = ids.flatMap((id) => data.history.items[id].slice().reverse()
      .map(([day, ask, bid, mid, samples]) => [names.get(id) ?? id, day, ask, bid, mid, samples]));
    summary.textContent = (words ? `${plural(ids.length, "item")}, ` : "Watched items, ") +
      plural(rows.length, "day") + (rows.length > HISTORY_LIMIT
        ? `, showing the first ${count(HISTORY_LIMIT)}. Filter to narrow them down.` : ".") +
      (words ? "" : " Type to search every item.");
    const byName = new Map([...names].map(([id, name]) => [name, id]));
    holder.replaceChildren(dataTable(columns, rows.slice(0, HISTORY_LIMIT),
                                     (row) => byName.get(row[0]) ?? row[0]));
  }

  filter.addEventListener("input", () => { view.historyFilter = filter.value; draw(); });
  draw();
  return [el("h1", {}, "History"),
          note(`Daily medians per item over the last ${data.history.days.length} UTC days.`),
          el("div", { class: "controls" }, filter), summary, holder];
}

function aboutPage() {
  const settings = Object.entries(data.settings).map(([name, value]) => [name, value]);
  return [
    el("h1", {}, "About"),
    el("p", {}, "A scheduled job on GitHub collects Bazaar prices four times a day and rebuilds " +
                "this site. Every figure was calculated when the site was built, on " +
                `${localTime(data.built_ms)}.`),
    section("Settings",
      note("From settings.toml in the repository. Change them there; the next run uses them. " +
           "Capital and the Quick Forge switch at the top are kept in this browser only. With a " +
           "capital, rows that need more than it (one unit, one craft or one Forge job) are left " +
           "out, and hourly profit capacities are scaled down when an hour of trading costs more " +
           "than it. The workbook download uses settings.toml as it is, with no capital limit."),
      dataTable([{ header: "Setting" }, { header: "Value" }], settings)),
    section("What every column means",
      note("The workbook's tabs and these pages share the same columns."),
      dataTable([{ header: "Page or tab" }, { header: "Column" }, { header: "Meaning" }],
                data.about)),
    section("Sources",
      el("ul", {},
        el("li", {}, "Prices, items and the mayor: the public Hypixel API."),
        el("li", {}, "5-minute price history for watched items: ",
           el("a", { href: "https://skytrack.twango.dev", rel: "noopener noreferrer" }, "Skytrack"),
           "."),
        el("li", {}, "Recipes: the ",
           el("a", { href: "https://github.com/NotEnoughUpdates/NotEnoughUpdates-REPO",
                     rel: "noopener noreferrer" }, "NotEnoughUpdates repository"),
           ", MIT licence (the full notice is at the bottom of every page)."),
        el("li", {}, "Refresh prices fetches the Bazaar from the Hypixel API in your browser and " +
                     "recalculates the flips, the Market and the Item page with it, using the " +
                     "same rules as the scheduled job. Baselines, the usual daily move, change " +
                     "rates, Forge and crafts stay from the latest run. Reload the page to go " +
                     "back to the run's prices."),
        el("li", {}, "Not affiliated with or endorsed by Hypixel."))),
  ];
}

const RENDER = { today: todayPage, flip: flipPage, make: makePage, item: itemPage,
                 market: marketPage, history: historyPage, about: aboutPage };

// Start ------------------------------------------------------------------------------------

async function start() {
  document.getElementById("login").addEventListener("submit", login);
  document.getElementById("lock").addEventListener("click", lock);
  document.getElementById("workbook").addEventListener("click", downloadWorkbook);
  document.getElementById("refresh").addEventListener("click", refreshPrices);
  window.addEventListener("hashchange", render);
  const remembered = await rememberedKey().catch(() => undefined);
  if (!remembered) return;
  loginMessage("Unlocking…");
  try {
    await unlock(remembered);
  } catch (error) {
    if (error instanceof WrongKey) {
      await forgetKey().catch(() => {});
      loginMessage("The password has changed. Enter the new one.");
    } else {
      loginMessage(error.message);
    }
  }
}

start();
