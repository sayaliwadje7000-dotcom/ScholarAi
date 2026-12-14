from __future__ import annotations

import re
import time
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.core.opportunity_provider_config import OpportunityProviderSettings
from app.integrations.opportunities.base import BaseOpportunityProvider
from app.integrations.opportunities.exceptions import OpportunityProviderResponseError


class _EventLinkParser(HTMLParser):
    """Read event links and their visible titles from Python.org's calendar."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            title = " ".join("".join(self._text).split())
            path = urlparse(self._href).path
            if title and path.startswith("/events/") and path != "/events/":
                self.links.append((self._href, title))
            self._href = None
            self._text = []


class PythonEventsProvider(BaseOpportunityProvider):
    """Upcoming Python community events listed by the Python Software Foundation."""

    provider_name = "python_events"
    EVENTS_URL = "https://www.python.org/events/"
    CACHE_SECONDS = 3600
    GENERIC_TERMS = {"event", "community"}

    def __init__(self, client: httpx.AsyncClient, settings: OpportunityProviderSettings):
        super().__init__(client=client, settings=settings)
        self._cache: tuple[float, list[dict[str, Any]]] | None = None

    async def search(self, query: str, limit: int = 10, **filters) -> list[dict[str, Any]]:
        query_terms = self._terms(query)
        if "python" not in query_terms:
            return []
        topic_terms = query_terms - self.GENERIC_TERMS - {"python"}
        records = await self._events()
        matches = []
        for record in records:
            title_terms = self._terms(record["title"])
            if not topic_terms.issubset(title_terms):
                continue
            matches.append(record)
        return matches[:min(limit, self.settings.max_results_per_provider)]

    async def _events(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        if self._cache and now - self._cache[0] < self.CACHE_SECONDS:
            return self._cache[1]
        try:
            async with self._semaphore:
                response = await self.client.get(self.EVENTS_URL)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OpportunityProviderResponseError("Python.org events are temporarily unavailable.") from exc

        parser = _EventLinkParser()
        parser.feed(response.text)
        records = []
        seen = set()
        for href, title in parser.links:
            url = urljoin(self.EVENTS_URL, href)
            if url in seen:
                continue
            seen.add(url)
            title_terms = self._terms(title)
            event_type = "workshop" if "workshop" in title_terms else "conference"
            records.append({
                "provider": self.provider_name,
                "external_id": url,
                "title": title,
                "description": f"Upcoming Python community event listed on Python.org. Open the official listing for dates, location, and registration details.",
                "opportunity_type": event_type,
                "organizer": "Python community",
                "official_url": url,
                "source_url": self.EVENTS_URL,
                "application_url": url,
                "location": None,
                "is_remote": False,
                "status": "upcoming",
                "opportunity_metadata": {"source": "Python.org events calendar"},
            })
        self._cache = (now, records)
        return records

    @staticmethod
    def _terms(value: str) -> set[str]:
        tokens = re.findall(r"[a-z0-9]+", value.casefold())
        normalized = {token[:-1] if token.endswith("s") and len(token) > 4 else token for token in tokens}
        return normalized

