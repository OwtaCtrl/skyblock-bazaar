"""Price history statistics.

Samples are (sample_ms, ask, bid) tuples sorted by time, from any source.
Daily figures use UTC days and only quotes with both sides present and
bid <= ask, so ask, bid and midpoint describe the same moments.
Intraday figures need dense samples (Skytrack's 5-minute quotes).
"""

import math
import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

SAMPLE_GAP_MS = 10 * 60 * 1000   # consecutive samples further apart than this aren't compared
END_TOLERANCE_MS = 150 * 1000    # half of Skytrack's 5-minute spacing (measured: 300 s, ±20 s)
MIN_HORIZON_MS = 5 * 60 * 1000


@dataclass(frozen=True)
class Day:
    ask: float
    bid: float
    mid: float
    samples: int


@dataclass(frozen=True)
class Baseline:
    ask: float | None
    bid: float | None
    mid: float | None
    days: int        # completed days that had quotes
    window: int      # days asked for


@dataclass(frozen=True)
class Moves:
    windows: int
    down: int
    up: int

    @property
    def down_share(self):
        return self.down / self.windows if self.windows else None

    @property
    def up_share(self):
        return self.up / self.windows if self.windows else None


def utc_day(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date()


def valid(ask, bid):
    return (ask is not None and bid is not None and math.isfinite(ask)
            and 0 < bid <= ask)


def daily(samples):
    """{UTC date: Day} from the median of each day's paired quotes."""
    by_day = {}
    for ms, ask, bid in samples:
        if valid(ask, bid):
            by_day.setdefault(utc_day(ms), []).append((ask, bid))
    return {day: Day(statistics.median(ask for ask, _ in quotes),
                     statistics.median(bid for _, bid in quotes),
                     statistics.median((ask + bid) / 2 for ask, bid in quotes),
                     len(quotes))
            for day, quotes in sorted(by_day.items())}


def baseline(days, before, window):
    """Median of the daily medians over the `window` completed days before `before`."""
    chosen = [days[day] for offset in range(1, window + 1)
              if (day := before - timedelta(days=offset)) in days]
    if not chosen:
        return Baseline(None, None, None, 0, window)
    return Baseline(statistics.median(day.ask for day in chosen),
                    statistics.median(day.bid for day in chosen),
                    statistics.median(day.mid for day in chosen),
                    len(chosen), window)


def daily_volatility(days, before, lookback):
    """Standard deviation of day-to-day midpoint changes, as a fraction.

    Uses consecutive completed days within `lookback` days before `before`.
    Needs at least three changes; returns None otherwise.
    """
    changes = []
    for offset in range(1, lookback):
        today, yesterday = before - timedelta(days=offset), before - timedelta(days=offset + 1)
        if today in days and yesterday in days:
            changes.append(days[today].mid / days[yesterday].mid - 1)
    return statistics.stdev(changes) if len(changes) >= 3 else None


def _series(samples, side):
    index = 1 if side == "ask" else 2
    return [(sample[0], sample[index]) for sample in samples if sample[index] is not None]


def move_frequency(samples, horizon_ms, threshold, side="ask"):
    """How often `side` moved by at least `threshold` (a fraction) within `horizon_ms`.

    Each sample starts a window. Its end is the sample nearest to start +
    horizon, accepted only within END_TOLERANCE_MS of it, so gaps in the data
    and the end of the series don't produce shorter windows. Overlapping
    windows make this a frequency, not a count of events.
    """
    series = _series(samples, side)
    horizon_ms = max(horizon_ms, MIN_HORIZON_MS)
    windows = down = up = 0
    end = 0
    for start, (start_ms, start_price) in enumerate(series):
        target = start_ms + horizon_ms
        end = max(end, start)
        while end + 1 < len(series) and series[end + 1][0] <= target:
            end += 1
        nearest = end
        if end + 1 < len(series) and series[end + 1][0] - target < target - series[end][0]:
            nearest = end + 1
        end_ms, end_price = series[nearest]
        if nearest == start or abs(end_ms - target) > END_TOLERANCE_MS:
            continue
        windows += 1
        change = end_price / start_price - 1
        down += change <= -threshold
        up += change >= threshold
    return Moves(windows, down, up)


def change_rate(samples, side):
    """How many times per hour the best price on `side` changed between samples.

    Sampling every 5 minutes misses changes that reverse in between, so this
    is a lower bound on how contested the top spot is.
    """
    series = _series(samples, side)
    changes, covered_ms = 0, 0
    for (earlier_ms, earlier), (later_ms, later) in zip(series, series[1:]):
        if later_ms - earlier_ms <= SAMPLE_GAP_MS:
            covered_ms += later_ms - earlier_ms
            changes += later != earlier
    return changes / (covered_ms / 3_600_000) if covered_ms else None
