"""Settings from a TOML file, for runs without a workbook, such as the GitHub job.

The file uses the same keys as the workbook's Settings tab (see settings.FIELDS),
plus `watched_items`, a list of product IDs or names. Anything left out uses
the default, so the file only needs the values that differ.
"""

import tomllib
from pathlib import Path

from . import settings

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "settings.toml"
WATCHED_KEY = "watched_items"


def load(path=DEFAULT_PATH):
    """(Settings, watched item texts, problems). A missing file raises FileNotFoundError."""
    raw, watched, problems = read(path)
    parsed, more = settings.parse(raw)
    return parsed, watched, problems + more


def read(path=DEFAULT_PATH):
    """(raw values of the known settings, watched item texts, problems), unparsed, as the
    workbook's Settings tab gives them to update.build_report."""
    path = Path(path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{path.name} isn't valid TOML: {error}") from None

    problems = []
    watched = raw.pop(WATCHED_KEY, None)
    if watched is None:
        watched = list(settings.DEFAULT_WATCHED)
    elif not isinstance(watched, list) or not all(isinstance(item, str) for item in watched):
        problems.append(f"{path.name}: {WATCHED_KEY} should be a list of item names or IDs. "
                        "Using the default list until it is fixed.")
        watched = list(settings.DEFAULT_WATCHED)
    else:
        watched = [item.strip() for item in watched if item.strip()]

    unknown = sorted(set(raw) - set(settings.FIELDS))
    if unknown:
        problems.append(f"{path.name}: unknown setting(s) {', '.join(unknown)} are ignored.")
    return {key: value for key, value in raw.items() if key in settings.FIELDS}, watched, problems
