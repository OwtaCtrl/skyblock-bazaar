"""Number formatting the way players write it: 12.35m, 1.2b, 850.5k."""


def coins(value):
    if value is None:
        return "n/a"
    size = abs(value)
    if size >= 1e9:
        return f"{value / 1e9:.2f}b"
    if size >= 1e6:
        return f"{value / 1e6:.2f}m"
    if size >= 1e4:
        return f"{value / 1e3:.1f}k"
    return f"{value:,.1f}"


def units(count):
    return f"{count:,} unit" if count == 1 else f"{count:,} units"


def pct(fraction, signed=True):
    if fraction is None:
        return "n/a"
    return f"{fraction * 100:+.1f}%" if signed else f"{fraction * 100:.1f}%"


def duration(hours):
    if hours is None:
        return "never (no trades)"
    if hours < 1:
        return f"{max(1, round(hours * 60))} min"
    if hours < 48:
        return f"{hours:.1f} h"
    return f"{hours / 24:.1f} days"


def age(ms):
    return duration(ms / 3_600_000)


def rate(per_hour):
    return "n/a" if per_hour is None else f"{per_hour:,.1f}/h"
