"""HTTP helpers shared by the data sources."""

import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

USER_AGENT = "SkyblockBazaarLocal/1.0"
TIMEOUT_S = 60


class NotFound(OSError):
    """The server answered 404, for example an item a source doesn't track."""


def fetch_bytes(url, headers=None):
    request = Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urlopen(request, timeout=TIMEOUT_S) as response:
            return response.read()
    except HTTPError as error:
        if error.code == 404:
            raise NotFound(url) from error
        raise


def fetch_json(url):
    return json.loads(fetch_bytes(url))
