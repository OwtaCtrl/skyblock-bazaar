// Live refresh: the flips and the Market recalculated in the browser from a fresh Bazaar
// download. A port of hypixel.parse_bazaar, the price parts of profile.build, the Market
// columns and strategies/flip.py. History-based figures (baselines, the usual daily move,
// change rates, Skytrack) come from the latest run. tests/test_website.py runs both versions
// on the same Bazaar data and checks that every figure and sentence matches.

import { byRank } from "./lists.js";

export const BAZAAR_URL = "https://api.hypixel.net/v2/skyblock/bazaar";
const MAX_TIMESTAMP_MS = 253402300799000;
const NEAR_TOP = 0.01;
const DEPTH_BAND = 0.05;
const TICK = 0.1;
const BUSY_PER_HOUR = 10;
const QUICK_STATUS = { buyVolume: "ask_units_total", buyOrders: "ask_orders_total",
                       sellVolume: "bid_units_total", sellOrders: "bid_orders_total",
                       buyMovingWeek: "instant_buys_7d", sellMovingWeek: "instant_sells_7d" };

// Python's rounding and number formatting --------------------------------------------------
// Python rounds exact halves to even; JavaScript rounds them up. Every figure that reaches a
// sentence goes through these, so "1.125m" reads "1.12m" in both.

export function pyRound(x) {
  const floor = Math.floor(x);
  const part = x - floor;
  if (part !== 0.5) return part > 0.5 ? floor + 1 : floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

// format(x, ".{digits}f"), with thousands separators for ",.{digits}f".
export function pyFixed(x, digits, commas = false) {
  const size = Math.abs(x);
  const [whole, fraction] = size.toFixed(100).split(".");   // the exact binary value
  let text = size.toFixed(digits);
  if (/^50*$/.test(fraction.slice(digits))) {                // an exact half: round to even
    const down = digits ? `${whole}.${fraction.slice(0, digits)}` : whole;
    if (Number(down[down.length - 1]) % 2 === 0) text = down;
  }
  if (commas) {
    const [integer, decimals] = text.split(".");
    text = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (decimals === undefined ? "" : `.${decimals}`);
  }
  return (x < 0 || Object.is(x, -0) ? "-" : "") + text;
}

// skyblock/fmt.py
export function coins(value) {
  if (value === null || value === undefined) return "n/a";
  const size = Math.abs(value);
  if (size >= 1e9) return `${pyFixed(value / 1e9, 2)}b`;
  if (size >= 1e6) return `${pyFixed(value / 1e6, 2)}m`;
  if (size >= 1e4) return `${pyFixed(value / 1e3, 1)}k`;
  return pyFixed(value, 1, true);
}

export function pct(fraction) {
  if (fraction === null || fraction === undefined) return "n/a";
  const text = pyFixed(fraction * 100, 1);
  return `${text.startsWith("-") ? "" : "+"}${text}%`;
}

export function duration(hours) {
  if (hours === null || hours === undefined) return "never (no trades)";
  if (hours < 1) return `${Math.max(1, pyRound(hours * 60))} min`;
  if (hours < 48) return `${pyFixed(hours, 1)} h`;
  return `${pyFixed(hours / 24, 1)} days`;
}

const whole = (count) => pyFixed(count, 0, true);
const general = (value) => String(Number(value.toPrecision(6)));   // Python's :g, for settings

// Parsing (skyblock/hypixel.py) --------------------------------------------------------------

function levels(entries, highestFirst) {
  if (!Array.isArray(entries)) throw new TypeError("not a list of levels");
  const parsed = entries.map((entry) => {
    const price = entry.pricePerUnit, units = entry.amount, orders = entry.orders;
    if (typeof price !== "number" || !Number.isFinite(price) || price <= 0
        || !Number.isInteger(units) || units <= 0 || !Number.isInteger(orders) || orders <= 0) {
      throw new TypeError("invalid order book level");
    }
    return [price, units, orders];
  });
  return parsed.sort((a, b) => (highestFirst ? b[0] - a[0] : a[0] - b[0]));
}

function sideSummary(prefix, side) {
  const best = side.length ? side[0][0] : null;
  const within = (fraction) => (best === null ? []
    : side.filter(([price]) => Math.abs(price - best) <= best * fraction));
  const sum = (chosen, at) => chosen.reduce((total, level) => total + level[at], 0);
  const top = within(0), near = within(NEAR_TOP), band = within(DEPTH_BAND);
  return {
    [prefix]: best,
    [`${prefix}_units_top`]: sum(top, 1), [`${prefix}_orders_top`]: sum(top, 2),
    [`${prefix}_units_1pct`]: sum(near, 1), [`${prefix}_orders_1pct`]: sum(near, 2),
    [`${prefix}_units_5pct`]: sum(band, 1), [`${prefix}_levels`]: side.length,
  };
}

// {snapshot_ms, products: Map(product ID -> {asks, bids, summary}), skipped: [product IDs]}
export function parseBazaar(payload) {
  const products = payload?.products;
  if (payload?.success !== true || !products || typeof products !== "object"
      || Array.isArray(products) || !Object.keys(products).length) {
    throw new Error("Hypixel's answer didn't contain a Bazaar snapshot.");
  }
  const snapshot = payload.lastUpdated;
  if (!Number.isInteger(snapshot) || snapshot <= 0 || snapshot > MAX_TIMESTAMP_MS) {
    throw new Error("Hypixel's answer has no valid time.");
  }
  const parsed = new Map();
  const skipped = [];
  for (const [id, product] of Object.entries(products)) {
    try {
      const asks = levels(product.buy_summary, false);
      const bids = levels(product.sell_summary, true);
      const totals = {};
      for (const [field, column] of Object.entries(QUICK_STATUS)) {
        const value = product.quick_status[field];
        if (!Number.isInteger(value) || value < 0) throw new TypeError("invalid count");
        totals[column] = value;
      }
      parsed.set(id, { asks, bids, summary: { ...sideSummary("ask", asks),
                                              ...sideSummary("bid", bids), ...totals } });
    } catch {
      skipped.push(id);   // one malformed product shouldn't block the rest
    }
  }
  return { snapshot_ms: snapshot, products: parsed, skipped };
}

// One item (skyblock/book.py, rules.py and profile.py) ---------------------------------------

const outbid = (bid) => (pyRound(bid * 10) + 1) / 10;
const undercut = (ask) => (pyRound(ask * 10) - 1) / 10;

function priceAfter(side, unitsAhead) {
  let seen = 0;
  for (const [price, available] of side) {
    seen += available;
    if (seen > unitsAhead) return price;
  }
  return side.length ? side[side.length - 1][0] : null;
}

// book.fill: what taking `quantity` units from one side costs, from the best level on.
export function fill(side, quantity) {
  let units = 0, coins = 0, worst = null;
  for (const [price, available] of side) {
    if (units >= quantity) break;
    const take = Math.min(available, quantity - units);
    units += take;
    coins += take * price;
    worst = price;
  }
  return { units, coins, worst, complete: units >= quantity };
}

const filled = (side, quantity) => fill(side, quantity).units;

// The live figures for one item. `run` holds what comes from the latest run: name, 3-day and
// 7-day offer and midpoint, days of history, usual daily move and change rates.
export function liveProfile(book, run, settings, quantity = 1) {
  const summary = book.summary;
  const ask = summary.ask, bid = summary.bid;
  const buys = summary.instant_buys_7d / 168;
  const sells = summary.instant_sells_7d / 168;
  const horizon = settings.thin_top_minutes / 60;
  const mid = ask && bid ? (ask + bid) / 2 : null;
  const deviation = mid && run.mid7 ? mid / run.mid7 - 1 : null;
  const sigmas = deviation !== null && run.volatility ? deviation / run.volatility : null;
  let flip = null;
  if (ask && bid) {
    const buyPrice = outbid(bid), sellPrice = undercut(ask);
    const profit = sellPrice * (1 - settings.tax_rate) - buyPrice;
    flip = { buy_price: buyPrice, sell_price: sellPrice, profit,
             break_even_drop: 1 - buyPrice / (1 - settings.tax_rate) / sellPrice,
             return_rate: profit / buyPrice };
  }
  const profile = {
    ...run, summary, ask, bid, mid, deviation, sigmas, flip, quantity,
    instant_buys_per_hour: buys, instant_sells_per_hour: sells,
    realistic_ask: priceAfter(book.asks, buys * horizon),
    realistic_bid: priceAfter(book.bids, sells * horizon),
    bought_now: filled(book.asks, quantity), sold_now: filled(book.bids, quantity),
    buy_orders: Math.ceil(quantity / settings.max_units_per_buy_order),
  };
  profile.highlights = highlights(profile, settings);
  profile.flags = flags(profile, settings);
  return profile;
}

function highlights(p, settings) {
  const busy = Math.min(p.instant_buys_per_hour, p.instant_sells_per_hour) >= BUSY_PER_HOUR;
  if (p.flip && busy && p.flip.return_rate > settings.wide_spread) {
    return [`Wide spread: a flip returns ${pct(p.flip.return_rate)} in a busy market. It may ` +
            `close quickly, and the weekly volume may not have traded at these prices.`];
  }
  return [];
}

function flags(p, settings) {
  const notes = [];
  if (p.ask === null) notes.push("No sell offers: there is nothing to buy right now.");
  if (p.bid === null) notes.push("No buy orders: there is nothing to sell into right now.");
  if (p.flip && p.flip.profit <= 0) {
    notes.push("Outbidding the top bid and undercutting the top ask loses money after tax.");
  }
  if (p.deviation !== null && p.sigmas !== null && Math.abs(p.deviation) >= settings.spike_min_move
      && Math.abs(p.sigmas) >= settings.spike_sigmas) {
    notes.push(`Price ${p.deviation > 0 ? "spike" : "dip"}: the midpoint is ${pct(p.deviation)} ` +
               `against the 7-day level, ${pyFixed(Math.abs(p.sigmas), 1)} times its usual daily move.`);
  }
  const s = p.summary;
  const minutes = general(settings.thin_top_minutes);
  if (p.ask && p.realistic_ask && p.realistic_ask > p.ask * 1.01
      && p.realistic_ask - p.ask > TICK + 1e-9) {
    notes.push(`Thin top of the sell side: ${whole(s.ask_units_top)} units at ${coins(p.ask)}. ` +
               `About ${minutes} minutes of instant buys would lift the lowest offer to ` +
               `${coins(p.realistic_ask)}.`);
  }
  if (p.bid && p.realistic_bid && p.realistic_bid < p.bid * 0.99
      && p.bid - p.realistic_bid > TICK + 1e-9) {
    notes.push(`Thin top of the buy side: ${whole(s.bid_units_top)} units at ${coins(p.bid)}. ` +
               `About ${minutes} minutes of instant sells would drop the highest order to ` +
               `${coins(p.realistic_bid)}.`);
  }
  const quantity = p.quantity;
  if (p.ask && p.bought_now < quantity) {
    notes.push(`Visible sell offers hold only ${whole(p.bought_now)} units. Buying ` +
               `${whole(quantity)} now would go deeper than Hypixel shows.`);
  }
  if (p.bid && p.sold_now < quantity) {
    notes.push(`Visible buy orders absorb only ${whole(p.sold_now)} of ${whole(quantity)} units ` +
               `if you need to sell right away.`);
  }
  if (p.buy_orders > 1) {
    let note = `Needs ${whole(p.buy_orders)} buy orders of up to ` +
               `${whole(settings.max_units_per_buy_order)} units`;
    if (p.buy_orders > settings.order_slots) note += `, more than your ${settings.order_slots} order slots`;
    notes.push(`${note}.`);
  }
  if (p.flip && quantity * p.flip.sell_price > settings.sell_offer_cap_coins) {
    notes.push(`Listing ${whole(quantity)} would pass the ${coins(settings.sell_offer_cap_coins)} ` +
               `limit on coins in sell offers at once.`);
  }
  return notes;
}

// The Market columns that change with prices; every other column comes from the run.
const versus = (value, base) => (value && base ? value / base - 1 : null);
const LIVE_COLUMNS = {
  "Lowest offer": (p) => p.ask,
  "Highest order": (p) => p.bid,
  "Flip profit": (p) => (p.flip ? p.flip.profit : null),
  "Flip return": (p) => (p.flip ? p.flip.return_rate : null),
  "Instant buys/h": (p) => p.instant_buys_per_hour,
  "Instant sells/h": (p) => p.instant_sells_per_hour,
  "Offers at top": (p) => p.summary.ask_orders_top,
  "Offers within 1%": (p) => p.summary.ask_orders_1pct,
  "Orders at top": (p) => p.summary.bid_orders_top,
  "Orders within 1%": (p) => p.summary.bid_orders_1pct,
  "Offer units within 1%": (p) => p.summary.ask_units_1pct,
  "Order units within 1%": (p) => p.summary.bid_units_1pct,
  "Offer units total": (p) => p.summary.ask_units_total,
  "Order units total": (p) => p.summary.bid_units_total,
  "vs 3-day": (p) => versus(p.mid, p.mid3),
  "vs 7-day": (p) => p.deviation,
  "Move in daily moves": (p) => p.sigmas,
  "Realistic offer": (p) => p.realistic_ask,
  "Realistic order": (p) => p.realistic_bid,
  "Break-even drop": (p) => (p.flip ? p.flip.break_even_drop : null),
  "Warnings": (p) => [...p.highlights, ...p.flags].join(" "),
};

// Flips (skyblock/strategies/flip.py) --------------------------------------------------------

function warnings(p) {
  const notes = [...p.highlights, ...p.flags];
  if (p.days7 === 0) notes.push("No price history yet, so a spike can't be ruled out.");
  return notes;
}

// Python's a // b for positive floats.
function floorDivide(a, b) {
  const div = (a - (a % b)) / b;
  const floor = Math.floor(div);
  return div - floor > 0.5 ? floor + 1 : floor;
}

function activeRow(p, settings) {
  const flip = p.flip;
  const slower = Math.min(p.instant_buys_per_hour, p.instant_sells_per_hour);
  if (!flip || flip.profit <= 0 || slower <= 0 || flip.return_rate < settings.min_return) return null;
  const roundTrip = 1 / p.instant_sells_per_hour + 1 / p.instant_buys_per_hour;
  if (roundTrip > settings.active_max_hours) return null;
  const s = p.summary;
  return {
    action: `Flip ${p.name}`, product_id: p.product_id,
    rank: flip.profit * slower, profit: flip.profit, capital: flip.buy_price * slower,
    hours: roundTrip, flow: slower, deviation: p.deviation,
    risk: flip.break_even_drop, warnings: warnings(p), flagged: p.flags.length > 0,
    highlight: p.highlights.length > 0,
    reason: `Buy order at ${coins(flip.buy_price)}, sell offer at ${coins(flip.sell_price)}. Up ` +
            `to ${whole(slower)} units an hour trade on the slower side.`,
    details: {
      "Buy order": flip.buy_price, "Sell offer": flip.sell_price, "Return": flip.return_rate,
      "Instant buys/h": p.instant_buys_per_hour, "Instant sells/h": p.instant_sells_per_hour,
      "Offers within 1%": s.ask_orders_1pct, "Orders within 1%": s.bid_orders_1pct,
      "Offer changes/h": p.ask_changes, "Order changes/h": p.bid_changes,
    },
  };
}

function patientRow(p, settings) {
  const exits = [...(p.ask ? [undercut(p.ask)] : []), ...[p.ask3, p.ask7].filter((level) => level)];
  const exitPrice = exits.length ? Math.min(...exits) : null;
  if (!exitPrice || !p.flip) return null;
  const netExit = exitPrice * (1 - settings.tax_rate);
  const buyPrice = p.flip.buy_price;
  const profit = netExit - buyPrice;
  if (profit < settings.patient_min_profit) return null;
  const maxBid = netExit - settings.patient_min_profit;
  const buys = p.instant_buys_per_hour, sells = p.instant_sells_per_hour;
  if (!buys || !sells) return null;   // nothing traded on one side all week
  const hours = 1 / sells + 1 / buys;
  const notes = warnings(p);
  if (!p.days7) notes[notes.length - 1] = "No price history, so the exit is today's offer alone.";
  const s = p.summary;
  return {
    action: `Bid up to ${coins(maxBid)} for ${p.name}`, product_id: p.product_id,
    rank: profit, profit, capital: buyPrice, hours, flow: Math.min(buys, sells),
    deviation: p.deviation, risk: 1 - buyPrice / netExit,
    warnings: notes, flagged: p.flags.length > 0, highlight: p.highlights.length > 0,
    reason: `Buy order at ${coins(buyPrice)} now; sell around ${coins(exitPrice)}, the lowest ` +
            `recent offer level. Best case ${duration(hours)} to buy and sell one unit.`,
    details: {
      "Highest bid": maxBid, "Buy order now": buyPrice, "Conservative exit": exitPrice,
      "Offer now": p.ask, "3-day offer": p.ask3, "7-day offer": p.ask7, "Days of history": p.days7,
      "Units under the sell-offer limit": floorDivide(settings.sell_offer_cap_coins, exitPrice),
      "Instant buys/h": buys, "Instant sells/h": sells,
      "Offers within 1%": s.ask_orders_1pct, "Orders within 1%": s.bid_orders_1pct,
    },
  };
}

// Each list's seven figures, in lists.py's column order, and lists.capital_needs.
const LISTS = {
  active: {
    build: activeRow,
    values: (r) => [r.rank, r.profit, r.capital, r.hours === null ? null : r.hours * 60, r.flow,
                    r.deviation, r.risk],
    needs: (r) => [r.details["Buy order"], r.capital],
  },
  patient: {
    build: patientRow,
    values: (r) => [r.rank, r.details["Highest bid"], r.capital, r.hours, r.flow, r.deviation, r.risk],
    needs: (r) => [r.capital, null],
  },
};

// A list in the exported shape (skyblock/website.py's _list) with fresh rows.
function liveList(list, profiles, settings) {
  const spec = LISTS[list.key];
  const rows = profiles.map((p) => spec.build(p, settings)).filter(Boolean).sort(byRank);
  return { ...list, rows: rows.map((row) => {
    const [least, hour] = spec.needs(row);
    return { action: row.action, product_id: row.product_id, lead: null, values: spec.values(row),
             warnings: row.warnings.join(" "), reason: row.reason, highlight: row.highlight,
             flagged: row.flagged, rank: row.rank, min_capital: least, hour_capital: hour,
             details: list.detail_columns.map((column) => row.details[column.header] ?? null) };
  }) };
}

// Everything live refresh changes, from the site's data and a Bazaar download:
// {snapshot_ms, market, lists: {active, patient}, books, missing, unknown, skipped}.
// `books` maps each downloaded product ID to its order book, for the Item page's cost to buy now.
export function refresh(data, payload) {
  const parsed = parseBazaar(payload);
  const market = data.market;
  const at = Object.fromEntries(market.columns.map((column, index) => [column.header, index]));
  const runRows = new Map(market.rows.map((row) => [row[at["Product ID"]], row]));
  const profiles = new Map();
  let unknown = 0;
  // In product ID order, as the job reads them back from the database: two products can share
  // a name, and if they also rank exactly equal, this keeps them in the job's order.
  const byId = [...parsed.products].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  for (const [id, book] of byId) {
    const row = runRows.get(id);
    if (!row) {
      unknown += 1;   // new on the Bazaar: it gets history and a name with the next run
      continue;
    }
    const [mid3, mid7] = data.baseline_mids[id] ?? [null, null];
    profiles.set(id, liveProfile(book, {
      product_id: id, name: row[at["Name"]], mid3, mid7,
      ask3: row[at["3-day offer"]], ask7: row[at["7-day offer"]],
      days7: row[at["Days of history"]], volatility: row[at["Usual daily move"]],
      ask_changes: row[at["Offer changes/h"]], bid_changes: row[at["Order changes/h"]],
    }, data.settings));
  }
  const rows = market.rows.map((row) => {
    const p = profiles.get(row[at["Product ID"]]);
    if (!p) return row;   // not in this download: the run's figures stay
    return market.columns.map((column, index) =>
      (column.header in LIVE_COLUMNS ? LIVE_COLUMNS[column.header](p) : row[index]));
  });
  const live = [...profiles.values()];
  return {
    snapshot_ms: parsed.snapshot_ms,
    market: { columns: market.columns, rows },
    lists: { active: liveList(data.lists.active, live, data.settings),
             patient: liveList(data.lists.patient, live, data.settings) },
    books: parsed.products,
    missing: market.rows.length - profiles.size, unknown, skipped: parsed.skipped.length,
  };
}
