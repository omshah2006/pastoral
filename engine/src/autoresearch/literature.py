"""Literature search on Semantic Scholar, for agents, with the key kept by the engine.

Agents call the ``search_papers`` and ``paper_links`` tools; the engine makes the request with the
user's API key (from ``secrets.json`` in the data folder, never in an agent's environment) and returns
titles, years, venues, citation counts, links and short abstracts. ``paper_links`` walks the citation
graph one step: what a paper cites, or what cites it (Science One's Problem Investigator grounds its
brief the same way). Without a key the public rate limit applies.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

API = "https://api.semanticscholar.org/graph/v1"
FIELDS = "title,year,venue,citationCount,authors,url,externalIds,abstract,tldr"
SECRETS = "secrets.json"
KEY = "semantic_scholar_key"
ABSTRACT_CHARS = 600


def load_key(home: Path) -> str | None:
    try:
        return json.loads((home / SECRETS).read_text()).get(KEY) or None
    except (OSError, ValueError):
        return None


def save_key(home: Path, key: str | None) -> None:
    """Store (or with None, remove) the key in secrets.json, readable by the user only."""
    path = home / SECRETS
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        data = {}
    if key:
        data[KEY] = key.strip()
    else:
        data.pop(KEY, None)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)


class LiteratureError(Exception):
    pass


class SemanticScholar:
    def __init__(self, home: Path, *, http=None, min_interval: float = 1.05):
        self.home = home
        self.http = http  # a requests-like session; tests pass a fake
        self.min_interval = min_interval  # the keyed limit is one request per second
        self._lock = asyncio.Lock()
        self._last = 0.0

    @property
    def configured(self) -> bool:
        return load_key(self.home) is not None

    async def search(self, query: str, *, limit: int = 10, year: str = "") -> list[dict]:
        query = " ".join(str(query).split())
        if not query:
            raise LiteratureError("query is required")
        params: dict[str, Any] = {"query": query[:300], "limit": min(max(int(limit), 1), 25), "fields": FIELDS}
        if year:
            params["year"] = str(year)
        body = await self._get("/paper/search", params)
        return [paper(p) for p in body.get("data") or []]

    async def links(self, paper_id: str, *, direction: str = "citations", limit: int = 15) -> list[dict]:
        if direction not in ("citations", "references"):
            raise LiteratureError("direction must be 'citations' or 'references'")
        paper_id = str(paper_id).strip()
        if not paper_id or "/" in paper_id.replace("arXiv:", "").replace("DOI:", ""):
            raise LiteratureError("give a Semantic Scholar paper id, or arXiv:<id> / DOI:<doi>")
        inner = "citingPaper" if direction == "citations" else "citedPaper"
        fields = ",".join(f"{f}" for f in FIELDS.split(",") if f != "tldr")
        body = await self._get(f"/paper/{paper_id}/{direction}",
                               {"limit": min(max(int(limit), 1), 50), "fields": fields})
        return [paper(row.get(inner) or {}) for row in body.get("data") or [] if row.get(inner)]

    async def _get(self, path: str, params: dict) -> dict:
        async with self._lock:  # one request at a time, spaced out for the rate limit
            wait = self._last + self.min_interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                return await asyncio.to_thread(self._request, path, params)
            finally:
                self._last = time.monotonic()

    def _request(self, path: str, params: dict) -> dict:
        if self.http is None:
            import requests

            self.http = requests.Session()
        key = load_key(self.home)
        headers = {"x-api-key": key} if key else {}
        for attempt in range(3):
            r = self.http.get(API + path, params=params, headers=headers, timeout=30)
            if r.status_code == 429 and attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            if r.status_code == 404:
                raise LiteratureError("Semantic Scholar has no such paper")
            if r.status_code >= 400:
                raise LiteratureError(f"Semantic Scholar returned {r.status_code}: {r.text[:200]}")
            return r.json()
        raise LiteratureError("Semantic Scholar is rate-limiting; try again in a minute")


def paper(p: dict) -> dict:
    ids = p.get("externalIds") or {}
    abstract = (p.get("tldr") or {}).get("text") or p.get("abstract") or ""
    out = {
        "paper_id": p.get("paperId"),
        "title": p.get("title"),
        "year": p.get("year"),
        "venue": p.get("venue") or None,
        "citations": p.get("citationCount"),
        "authors": ", ".join(a.get("name", "") for a in (p.get("authors") or [])[:4])
        + (" et al." if len(p.get("authors") or []) > 4 else ""),
        "url": (f"https://arxiv.org/abs/{ids['ArXiv']}" if ids.get("ArXiv") else p.get("url")),
        "summary": abstract[:ABSTRACT_CHARS] + ("…" if len(abstract) > ABSTRACT_CHARS else ""),
    }
    return {k: v for k, v in out.items() if v not in (None, "")}
