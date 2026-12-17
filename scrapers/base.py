"""
Shared plumbing for the store scrapers: HTTP with retries, parsing helpers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from abc import ABC, abstractmethod
from datetime import date, timedelta
from typing import Any, Iterator, Optional

import httpx

from config import REQUEST_DELAY, REQUEST_RETRIES, REQUEST_TIMEOUT, USER_AGENT
from models import DiscountItem

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "de-DE,de;q=0.9",
}


class StoreBlocked(Exception):
    """The store refused automated access (HTTP 403 / bot challenge). Not retried."""


class StoreUnavailable(Exception):
    """The store could not be reached or returned unusable data."""


class BaseScraper(ABC):
    store_id = "store"
    store_name = "Store"
    request_delay = REQUEST_DELAY  # pause between requests to this store
    retry_backoff = 1.5  # seconds * attempt before retrying

    def __init__(self, plz: str):
        self.plz = plz
        self.location: Optional[str] = None  # set when offers are localised to a branch
        self.offers_scanned = 0

    @abstractmethod
    async def fetch_offers(self) -> list[DiscountItem]:
        """Return every current offer the store publishes (not yet filtered)."""

    async def enrich(self, items: list[DiscountItem]) -> None:
        """Optional second pass on the vegan matches only (e.g. fetch detail pages)."""

    # ------------------------------------------------------------------ HTTP
    def client(self, **kwargs) -> httpx.AsyncClient:
        headers = {**DEFAULT_HEADERS, **kwargs.pop("headers", {})}
        return httpx.AsyncClient(
            headers=headers, timeout=REQUEST_TIMEOUT, follow_redirects=True, **kwargs
        )

    async def request(
        self, client: httpx.AsyncClient, method: str, url: str, **kwargs
    ) -> httpx.Response:
        """Request with retries on network errors, 429 and 5xx. Raises on failure."""
        last_error = ""
        for attempt in range(1, REQUEST_RETRIES + 1):
            try:
                resp = await client.request(method, url, **kwargs)
            except httpx.HTTPError as e:
                last_error = f"{type(e).__name__}: {e}"
            else:
                if resp.status_code in (200, 204):  # 204: endpoint has nothing right now
                    return resp
                if resp.status_code == 403 or _looks_like_challenge(resp):
                    raise StoreBlocked(
                        f"{_host(url)} refuses automated requests (HTTP {resp.status_code})"
                    )
                # 401 is included: lidl.de's search API answers 401/500 intermittently
                if resp.status_code not in (401, 429, 500, 502, 503, 504):
                    raise StoreUnavailable(f"HTTP {resp.status_code} from {_host(url)}")
                last_error = f"HTTP {resp.status_code}"
            logger.warning("[%s] %s %s failed (%s), attempt %d/%d",
                           self.store_name, method, url, last_error, attempt, REQUEST_RETRIES)
            if attempt < REQUEST_RETRIES:
                await asyncio.sleep(self.retry_backoff * attempt)
        raise StoreUnavailable(f"{_host(url)} unreachable ({last_error})")

    async def get(self, client: httpx.AsyncClient, url: str, **kwargs) -> httpx.Response:
        return await self.request(client, "GET", url, **kwargs)

    async def pause(self) -> None:
        await asyncio.sleep(self.request_delay)

    # --------------------------------------------------------------- parsing
    @staticmethod
    def parse_price(value: Any) -> Optional[float]:
        """'1,99 €' / '1.99' / '1.234,56' / 1.99 -> float. None if not a price."""
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value) if value > 0 else None
        m = re.search(r"\d{1,3}(?:[.\s]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?", str(value))
        if not m:
            return None
        num = m.group(0).replace(" ", "")
        if "," in num:
            num = num.replace(".", "").replace(",", ".")
        elif num.count(".") > 1 or re.fullmatch(r"\d{1,3}\.\d{3}", num):
            num = num.replace(".", "")
        try:
            price = float(num)
        except ValueError:
            return None
        return price if price > 0 else None

    @staticmethod
    def clean(text: Any) -> str:
        if not text:
            return ""
        text = re.sub(r"<[^>]+>", " ", str(text))
        text = text.replace("­", "").replace(" ", " ").replace("&nbsp;", " ")
        return re.sub(r"\s+", " ", text).strip(" ,;")

    @classmethod
    def nice_brand(cls, brand: Any) -> Optional[str]:
        """'TRADER JOE'S' -> "Trader Joe's", 'K-BIO ORGANIC' -> 'K-Bio Organic'.
        Mixed-case brands ('iChoc') are left alone."""
        brand = cls.clean(brand)
        if not brand:
            return None
        if brand != brand.upper():
            return brand
        return re.sub(r"[A-Za-zÄÖÜäöüß]+", lambda m: m.group(0).capitalize(),
                      brand.lower()).replace("'S", "'s").replace("’S", "’s")

    @classmethod
    def split_brand(cls, name: str) -> tuple[Optional[str], str]:
        """'MELITTA Kaffee' -> ('Melitta', 'Kaffee'). Brands are written in capitals by
        most German discounters; returns (None, name) when there is no such prefix."""
        words = name.split()
        brand_words = []
        for w in words:
            letters = re.sub(r"[^A-Za-zÄÖÜäöüß]", "", w)
            if len(letters) >= 2 and letters.isupper():
                brand_words.append(w)
            else:
                break
        if not brand_words or len(brand_words) == len(words):
            return None, name
        brand = " ".join(brand_words).strip(" ,")
        return brand, " ".join(words[len(brand_words):]).strip(" ,")


# ------------------------------------------------------------------ helpers
def _host(url: str) -> str:
    return httpx.URL(url).host


def _looks_like_challenge(resp: httpx.Response) -> bool:
    if "text/html" not in resp.headers.get("content-type", ""):
        return False
    head = resp.text[:2000].lower()
    return "nur einen moment" in head or "just a moment" in head or "cf-chl" in head


def iso_week_range(year: int, week: int) -> tuple[str, str]:
    """Monday..Saturday of an ISO week (German store weeks end on Saturday)."""
    monday = date.fromisocalendar(year, week, 1)
    return monday.isoformat(), (monday + timedelta(days=5)).isoformat()


def iter_json_ld(html: str) -> Iterator[dict]:
    """Yield every JSON-LD object (flattening @graph) embedded in a page."""
    for m in re.finditer(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S
    ):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        for obj in stack:
            if isinstance(obj, dict):
                yield obj
                for g in obj.get("@graph", []) or []:
                    if isinstance(g, dict):
                        yield g
