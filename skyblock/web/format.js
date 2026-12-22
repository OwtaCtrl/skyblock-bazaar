// Number formats, named as skyblock/website.py's FORMATS maps the workbook's.

const whole = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const one = new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const two = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 1,
                                                 maximumFractionDigits: 1 });

export function format(value, kind) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value !== "number") return String(value);
  switch (kind) {
    case "int": return whole.format(value);
    case "one": return one.format(value);
    case "two": return two.format(value);
    case "pct": return percent.format(value);
    default: return String(value);
  }
}

const short = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });

// "2.5M": for chart axes, where the full figure is in the tooltip and the table.
export function compact(value) {
  return short.format(value);
}

const SUFFIXES = { k: 1e3, m: 1e6, b: 1e9, t: 1e12 };

// Coins as players write them: "1.5b", "250m", "40k" or "1,000,000". Blank is null (no limit);
// anything else that isn't a positive amount is NaN.
export function parseCoins(text) {
  const cleaned = String(text ?? "").trim().toLowerCase().replace(/[\s,_]/g, "");
  if (!cleaned) return null;
  const match = /^(\d+(?:\.\d+)?|\.\d+)([kmbt]?)$/.exec(cleaned);
  if (!match) return NaN;
  return Number(match[1]) * (SUFFIXES[match[2]] ?? 1);
}

export function isNumeric(kind) {
  return kind === "int" || kind === "one" || kind === "two" || kind === "pct";
}

// "2026-12-22 14:17" in the browser's local time.
export function localTime(ms) {
  if (!ms) return "never";
  const d = new Date(ms);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ` +
         `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function age(ms, now = Date.now()) {
  if (!ms) return "";
  const minutes = Math.max(0, Math.round((now - ms) / 60000));
  if (minutes < 120) return `${minutes} min`;
  const hours = minutes / 60;
  return hours < 48 ? `${Math.round(hours)} h` : `${Math.round(hours / 24)} days`;
}
