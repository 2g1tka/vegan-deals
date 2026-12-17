"""
EDEKA scraper (placeholder).

edeka.de answers automated requests with "Access Denied" (HTTP 403, Akamai bot
protection). We do not try to get around that: one request per run checks the
offers page, the run reports EDEKA as "blocked", and the app links to the
official offers page instead. EDEKA offers are market specific; if the site
ever becomes reachable this needs a real parser.
"""

from __future__ import annotations

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable

OFFERS_URL = "https://www.edeka.de/angebote/"


class EdekaScraper(BaseScraper):
    store_id = "edeka"
    store_name = "EDEKA"

    async def fetch_offers(self) -> list[DiscountItem]:
        async with self.client(headers={"Accept": "text/html"}) as client:
            await self.get(client, OFFERS_URL)  # raises StoreBlocked on 403
        raise StoreUnavailable("edeka.de answered, but reading EDEKA offers is not supported yet")
