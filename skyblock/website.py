"""The password-protected website: export the report, encrypt it, write the pages.

The pages in skyblock/web are public, like the rest of the repository. Every
figure goes into data.bin, and the workbook into workbook.bin, both encrypted
with a key derived from the site password. The browser derives the same key
and decrypts them; see web/lock.js, which must match this module.

Encrypted file layout: MAGIC, a 12-byte nonce, then AES-256-GCM with MAGIC
as associated data. The key is PBKDF2-HMAC-SHA256 of the password with SALT
and ITERATIONS. data.bin holds gzipped JSON; workbook.bin the .xlsx bytes.
"""

import gzip
import io
import json
import math
import os
import shutil
from datetime import date
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from . import lists, workbook
from .hypixel import clean_text
from .rules import forge_hours

MAGIC = b"SKYWEB1\n"
SALT = b"skyblock-bazaar/site/v1"   # fixed, so a browser can remember the derived key
ITERATIONS = 600_000
NONCE_BYTES = 12
PASSWORD_ENV = "SITE_PASSWORD"
WEB = Path(__file__).resolve().parent / "web"
PAGES = ["index.html", "style.css", "app.js", "lock.js", "format.js", "item.js", "lists.js",
         "live.js"]
DATA_VERSION = 4

# Number formats from the workbook, as the names the pages use (web/format.js).
FORMATS = {None: "text", lists.COINS: "int", lists.UNITS: "int", workbook.COINS: "one",
           lists.HOURS: "one", lists.RATE: "one", lists.DECIMAL: "two",
           lists.PERCENT: "pct", workbook.DATE: "date"}


class SiteError(Exception):
    """The password or an encrypted file isn't usable."""


# Encryption ---------------------------------------------------------------------------

def derive_key(password):
    if not password:
        raise SiteError(f"set {PASSWORD_ENV} to the site password")
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=SALT, iterations=ITERATIONS)
    return kdf.derive(password.encode("utf-8"))


def seal(key, plain):
    nonce = os.urandom(NONCE_BYTES)
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, plain, MAGIC)


def open_sealed(key, data):
    """The plain bytes of a sealed file. Only the tests and local checks need this."""
    if not data.startswith(MAGIC):
        raise SiteError("not an encrypted site file")
    nonce = data[len(MAGIC):len(MAGIC) + NONCE_BYTES]
    try:
        return AESGCM(key).decrypt(nonce, data[len(MAGIC) + NONCE_BYTES:], MAGIC)
    except InvalidTag:
        raise SiteError("wrong password or a damaged file") from None


def read_data(key, data):
    return json.loads(gzip.decompress(open_sealed(key, data)))


# Export -------------------------------------------------------------------------------

def _fmt(number_format):
    return FORMATS.get(number_format, "one")


def _clean(value):
    """JSON-safe values: dates as ISO text, and no NaN or infinity."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    return value


def _list(spec, items):
    """Every row of a list, ranked. The pages filter them by capital and cut them to the row
    limits (web/lists.js), so the cut isn't made here."""
    detail_names = list(items[0].details) if items else []

    def sample(name):   # the column's first value, for its number format
        return next((item.details[name] for item in items
                     if item.details.get(name) is not None), None)

    def row(item):
        least, hour = lists.capital_needs(spec.key, item)
        return {"action": item.action, "product_id": item.product_id,
                "lead": spec.lead[1](item) if spec.lead else None,
                "values": [value(item) for _, value, _, _ in spec.columns],
                "warnings": " ".join(item.warnings), "reason": item.reason,
                "highlight": item.highlight, "flagged": item.flagged,
                "rank": item.rank, "min_capital": least, "hour_capital": hour,
                "details": [item.details.get(name) for name in detail_names]}

    return {
        "key": spec.key, "title": spec.title, "note": spec.note,
        "lead": {"header": spec.lead[0], "format": "text", "meaning": spec.lead[2]}
        if spec.lead else None,
        "columns": [{"header": header, "format": _fmt(number_format), "meaning": meaning}
                    for header, _, number_format, meaning in spec.columns],
        "detail_columns": [{"header": name, "format": _fmt(lists.detail_format(name, sample(name)))}
                           for name in detail_names],
        "rows": [row(item) for item in items],
    }


# The website's Item page adds the cost of buying the quantity now, from the live order book
# that Refresh prices downloads. The workbook has no order books, so its Item tab goes without.
BUY_NOW = ("buy_now", "Cost to buy now", ("buy_now",), lists.COINS, None)


def _item_layout():
    """workbook.ITEM_LAYOUT with BUY_NOW after the cost at the highest order, whose note
    (pointing the workbook here) is dropped."""
    return [(title, [line for item in item_lines
                     for line in ([(*item[:4], None), BUY_NOW] if item[0] == "cost" else [item])])
            for title, item_lines in workbook.ITEM_LAYOUT]


def _without_quick_forge(report):
    """What the Quick Forge switch changes, from a report built with Quick Forge at 0."""
    if report is None:
        return None
    return {
        "forge": _list(lists.FORGE, report.plans.forge),
        "forge_hours": {p.product_id: p.forge_hours for p in report.profiles
                        if p.forge_hours is not None},
        "mayor": _mayor(report),
    }


def _mayor(report):
    mayor = report.mayor
    if not mayor:
        return None
    reduction = workbook.mayor_reduction(report)
    quick = report.settings.quick_forge
    return {
        "name": mayor["mayor"], "minister": mayor["minister"],
        "perks": [{"name": clean_text(perk["name"]), "holder": perk["holder"],
                   "description": clean_text(perk["description"])} for perk in mayor["perks"]],
        "election": [candidate["name"] for candidate in
                     (mayor.get("current_election") or {}).get("candidates", [])],
        "quick_forge": quick, "reduction": reduction,
        "factor": (1 - quick) * (1 - reduction),
        "perfect_hours": forge_hours(workbook.PERFECT_GEM_SECONDS, quick, reduction),
    }


def export(report, without_quick_forge=None):
    """Everything the pages show, as JSON-ready data. `without_quick_forge` is the same report
    built with Quick Forge at 0, for the page's switch; None leaves the switch out."""
    settings = report.settings
    plans = report.plans
    profiles = sorted(report.profiles, key=lambda p: (p.name.lower(), p.product_id))
    window = set(workbook.history_days(report))
    snapshot_ms = max((p.book.snapshot_ms for p in report.profiles), default=None)
    data = {
        "version": DATA_VERSION,
        "built_ms": report.built_ms,
        "snapshot_ms": snapshot_ms,
        "warnings": [f"{result.source} failed: {result.message}"
                     for result in report.results if not result.ok] + report.problems,
        "highlight_note": lists.HIGHLIGHT_NOTE,
        "settings": {key: getattr(settings, key) for key in settings.__dataclass_fields__},
        "lists": {key: _list(spec, getattr(plans, key)) for key, spec in lists.SPECS.items()},
        "without_quick_forge": _without_quick_forge(without_quick_forge),
        "routes": {
            "note": f"For a batch of {settings.forge_slots} jobs. Crafted routes buy a lower tier "
                    f"and craft it up. Used marks the route in the Forge list: the cheapest that "
                    f"fits your {settings.order_slots} order slots.",
            "columns": [{"header": header, "format": _fmt(number_format)}
                        for header, number_format, _ in lists.ROUTE_COLUMNS],
            "rows": [{"product_id": product, "values": values}
                     for product, values in lists.route_table(report)],
        },
        "books_left_out": plans.books_left_out,
        "unpriced": [{"recipe": item.action, "reason": item.reason,
                      "inputs": item.details.get("Inputs")} for item in plans.forge_unpriced],
        "mayor": _mayor(report),
        "watched": {
            "columns": [{"header": header, "format": _fmt(number_format)}
                        for header, number_format in workbook.WATCHED_COLUMNS],
            "rows": workbook.watched_rows(report),
        },
        "freshness": [{"source": source, "fetched_ms": fetched_ms}
                      for source, fetched_ms, _ in workbook.freshness(report)],
        "market": {
            "columns": [{"header": column.header, "format": _fmt(column.number_format),
                         "meaning": column.meaning} for column in workbook.MARKET_COLUMNS],
            "rows": [[column.value(p) for column in workbook.MARKET_COLUMNS] for p in profiles],
        },
        # For live refresh (web/live.js): the 3-day and 7-day midpoints, which the Market
        # columns don't carry. Every other history figure is a Market column.
        "baseline_mids": {p.product_id: [p.baseline3.mid, p.baseline7.mid] for p in profiles
                          if p.baseline3.mid is not None or p.baseline7.mid is not None},
        "history": {
            "days": [day.isoformat() for day in sorted(window)],
            "items": {p.product_id: [[day, figures.ask, figures.bid, figures.mid, figures.samples]
                                     for day, figures in sorted(p.days.items()) if day in window]
                      for p in profiles if any(day in window for day in p.days)},
        },
        "item_layout": [
            {"title": title,
             "lines": [{"name": name, "label": label,
                        "source": source if isinstance(source, str) else list(source),
                        "format": _fmt(number_format), "note": note}
                       for name, label, source, number_format, note in item_lines]}
            for title, item_lines in _item_layout()],
        "default_item": next((p.name for _, product in reversed(report.watched) if product
                              for p in report.profiles if p.product_id == product), None),
        "about": workbook.about_rows(),
    }
    return _clean(data)


# Building the site --------------------------------------------------------------------

def workbook_bytes(report):
    buffer = io.BytesIO()
    workbook.build(report).save(buffer)
    return buffer.getvalue()


def build(report, out_dir, password, without_quick_forge=None):
    """Write the pages and the encrypted files into out_dir. Returns {file name: size}.
    The workbook uses the report's own settings."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    key = derive_key(password)
    payload = json.dumps(export(report, without_quick_forge), separators=(",", ":"),
                         allow_nan=False).encode("utf-8")
    files = {
        "data.bin": seal(key, gzip.compress(payload, compresslevel=9, mtime=0)),
        "workbook.bin": seal(key, workbook_bytes(report)),
    }
    for name, content in files.items():
        (out_dir / name).write_bytes(content)
    for name in PAGES:
        shutil.copyfile(WEB / name, out_dir / name)
    return {path.name: path.stat().st_size for path in sorted(out_dir.iterdir()) if path.is_file()}
