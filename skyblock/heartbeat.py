"""The weekly heartbeat line in the README.

GitHub switches off scheduled jobs in a public repository after 60 days
without activity. The collector job commits nothing else, so once a week it
updates this one line and commits it.
"""

import re
from datetime import date, timedelta

PREFIX = "Collector heartbeat (updated weekly by the scheduled job): "
LINE = re.compile("^" + re.escape(PREFIX) + r"(\d{4}-\d{2}-\d{2})$", re.MULTILINE)
INTERVAL = timedelta(days=7)


def refresh(text, today):
    """(new text, changed). Updates the line when it is a week old or more; adds it if missing."""
    line = PREFIX + today.isoformat()
    found = LINE.search(text)
    if found is None:
        return text.rstrip("\n") + "\n\n" + line + "\n", True
    if today - date.fromisoformat(found.group(1)) < INTERVAL:
        return text, False
    return text[:found.start()] + line + text[found.end():], True
