"""
Netto Marken-Discount scraper.

netto-online.de currently answers automated requests with HTTP 403 (bot
protection). We do not try to get around that: the run reports Netto as
"blocked" and the app shows it as unavailable. If the site becomes reachable
again (e.g. from a different network), offers are read from schema.org
Product/Offer JSON-LD if the page provides it.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable, iter_json_ld

logger = logging.getLogger(__name__)

BASE = "https://www.netto-online.de"
OFFERS_URL = f"{BASE}/angebote"


class NettoScraper(BaseScraper):
    store_id = "netto"
    store_name = "Netto"

    async def fetch_offers(self) -> list[DiscountItem]:
        async with self.client(headers={"Accept": "text/html"}) as client:
            html = (await self.get(client, OFFERS_URL)).text  # raises StoreBlocked on 403
        items = [it for it in (self._map(o) for o in iter_json_ld(html)) if it]
        if not items:
            raise StoreUnavailable("netto-online.de answered, but without machine-readable offers")
        self.offers_scanned = len(items)
        return items

    def _map(self, p: dict) -> Optional[DiscountItem]:
        if p.get("@type") != "Product":
            return None
        offer = p.get("offers") if isinstance(p.get("offers"), dict) else {}
        price = self.parse_price(offer.get("price"))
        name = self.clean(p.get("name"))
        if not name or not price:
            return None
        brand = p.get("brand", {}).get("name") if isinstance(p.get("brand"), dict) else p.get("brand")
        return DiscountItem(
            store=self.store_name,
            product_name=name,
            brand=self.nice_brand(brand),
            description=self.clean(p.get("description"))[:300] or None,
            price=price,
            valid_from=offer.get("validFrom"),
            valid_to=offer.get("validThrough") or offer.get("priceValidUntil"),
            product_url=p.get("url") or OFFERS_URL,
            image_url=p.get("image") if isinstance(p.get("image"), str) else None,
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(asyncio.run(NettoScraper("12487").fetch_offers())[:5])
