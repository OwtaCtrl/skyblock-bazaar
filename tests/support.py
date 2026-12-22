"""Shared test helpers: fixture loading and a fake network."""

import io
import json
import zipfile
from pathlib import Path

from skyblock import http, hypixel, neu, skytrack

FIXTURES = Path(__file__).with_name("fixtures")
FAKE_SHA = "0123456789abcdef0123456789abcdef01234567"
# A slice of NEU's constants/enchants.json: Sharpness VI and VII only drop.
ENCHANTS = {"enchants_xp_cost": {"sharpness": [10, 15, 20, 25, 30, 100, 200],
                                 "life_steal": [20, 25, 30, 50, 200], "broken": "x"},
            "enchants": {}}


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def neu_zip(extra_files=None, sha=FAKE_SHA):
    """A zip shaped like GitHub's download of the NEU repository."""
    buffer = io.BytesIO()
    root = f"NotEnoughUpdates-REPO-{sha}"
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sorted((FIXTURES / "neu").glob("*.json")):
            archive.writestr(f"{root}/items/{path.name}", path.read_text(encoding="utf-8"))
        archive.writestr(f"{root}/README.md", "not an item")
        archive.writestr(f"{root}/constants/bazaarstocks.json", "{}")
        archive.writestr(f"{root}/constants/enchants.json", json.dumps(ENCHANTS))
        for name, content in (extra_files or {}).items():
            archive.writestr(f"{root}/items/{name}", content)
    return buffer.getvalue()


class FakeNet:
    """Serves fixtures by URL and records every request."""

    def __init__(self, sha=FAKE_SHA):
        self.sha = sha
        self.calls = []
        self.failures = {}  # url -> exception to raise
        self.json = {
            hypixel.BAZAAR_URL: load("hypixel_bazaar.json"),
            hypixel.ITEMS_URL: load("hypixel_items.json"),
            hypixel.ELECTION_URL: load("hypixel_election.json"),
            skytrack.url("ENCHANTED_DIAMOND"): load("skytrack/enchanted-diamond.json"),
        }

    def _serve(self, url):
        self.calls.append(url)
        if url in self.failures:
            raise self.failures[url]

    def fetch_json(self, url):
        self._serve(url)
        if url not in self.json:
            raise http.NotFound(url)
        return self.json[url]

    def fetch_bytes(self, url, headers=None):
        self._serve(url)
        if url == neu.COMMIT_URL:
            assert headers["Accept"] == neu.COMMIT_HEADERS["Accept"]
            return f"{self.sha}\n".encode()
        if url == neu.ZIP_URL.format(sha=self.sha):
            return neu_zip(sha=self.sha)
        raise http.NotFound(url)

    def count(self, url):
        return self.calls.count(url)
