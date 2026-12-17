"""Intraday Bazaar quotes from Skytrack, a third-party tracker.

Each item file holds about 35 days of quotes at 5-minute intervals as
[unix_seconds, ask, bid] rows. One request fetches one item, so the
collector only asks for items it is told to track. https://skytrack.twango.dev/docs
"""

import math
from urllib.parse import quote

URL = "https://skytrack.twango.dev/data/items/{}.json"


def slug(product_id):
    """ENCHANTED_DIAMOND -> enchanted-diamond, INK_SACK:3 -> ink-sack.3"""
    return quote(product_id.lower().replace("_", "-").replace(":", "."), safe="")


def url(product_id):
    return URL.format(slug(product_id))


def _price(value):
    if type(value) in (int, float) and math.isfinite(value) and value > 0:
        return float(value)
    return None


def parse_samples(payload):
    """Return (sample_ms, ask, bid) rows. A missing or invalid side is None."""
    samples = []
    for row in payload["bazaar"]["raw"]:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError(f"unexpected Skytrack row {row!r}")
        seconds, ask, bid = row
        if type(seconds) is not int or seconds <= 0:
            raise ValueError(f"invalid Skytrack timestamp {seconds!r}")
        samples.append((seconds * 1000, _price(ask), _price(bid)))
    return samples
