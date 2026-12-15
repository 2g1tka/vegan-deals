"""
Kaufland scraper.

* Branch: /.klstorefinder.json lists every store with postcode; we pick the one
  closest to the requested PLZ and render the offers page for it by sending
  the store id in the `x-aem-variant` cookie (what the site's store picker does).
* Offers: https://filiale.kaufland.de/angebote/uebersicht.html embeds the full
  offer list as JSON in `window.SSR[...] = {...}` (component "OfferTemplate"),
  including dates, descriptions, images and Kaufland Card prices.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Optional

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable

logger = logging.getLogger(__name__)

BASE = "https://filiale.kaufland.de"
OFFERS_URL = f"{BASE}/angebote/uebersicht.html"
STORE_FINDER_URL = f"{BASE}/.klstorefinder.json"


class KauflandScraper(BaseScraper):
    store_id = "kaufland"
    store_name = "Kaufland"

    async def fetch_offers(self) -> list[DiscountItem]:
        async with self.client() as client:
            store = await self._nearest_store(client)
            cookies = {}
            if store:
                cookies["x-aem-variant"] = store["n"]
                self.location = f"{store.get('cn', 'Kaufland')}, {store.get('sn', '')}".strip(", ")
            html = (await self.get(client, OFFERS_URL, cookies=cookies)).text
        offers = self.extract_offers(html)
        if not offers:
            raise StoreUnavailable("offer JSON not found on kaufland.de (layout changed?)")
        self.offers_scanned = len(offers)
        return [it for it in (self._map(o) for o in offers) if it]

    async def _nearest_store(self, client) -> Optional[dict]:
        try:
            stores = (await self.get(client, STORE_FINDER_URL)).json()
        except (StoreUnavailable, ValueError) as e:
            logger.warning("[Kaufland] store finder failed (%s), using default branch", e)
            return None
        return nearest_by_plz(stores, self.plz, key="pc")

    @staticmethod
    def extract_offers(html: str) -> list[dict]:
        """All offers from window.SSR, de-duplicated; each gets '_category'."""
        decoder = json.JSONDecoder()
        offers: dict[str, dict] = {}
        for m in re.finditer(r"window\.SSR\[[^\]]+\]\s*=\s*", html):
            try:
                obj, _ = decoder.raw_decode(html, m.end())
            except ValueError:
                continue
            offer_data = (obj.get("props") or {}).get("offerData") if isinstance(obj, dict) else None
            if not isinstance(offer_data, dict):
                continue
            for cycle in offer_data.get("cycles") or []:
                # main categories first, so an offer keeps its real category
                cats = sorted(cycle.get("categories") or [], key=lambda c: not c.get("main"))
                for cat in cats:
                    for o in cat.get("offers") or []:
                        oid = o.get("offerId") or o.get("klNr")
                        if oid and oid not in offers:
                            o["_category"] = cat.get("displayName")
                            offers[oid] = o
        return list(offers.values())

    def _map(self, o: dict) -> Optional[DiscountItem]:
        price = self.parse_price(o.get("price")) or self.parse_price(o.get("formattedPrice"))
        title = self.clean(o.get("title"))
        subtitle = self.clean(o.get("subtitle"))
        if not price or not (title or subtitle):
            return None
        if title and subtitle:
            # Title is usually the brand in capitals ("MILKA" / "Schokolade")
            if title == title.upper():
                brand, name = self.nice_brand(title), subtitle
            else:
                brand, name = None, f"{title} {subtitle}"
        else:
            brand, name = self.split_brand(title or subtitle)
            brand = self.nice_brand(brand)

        loyalty = self.parse_price(o.get("loyaltyFormattedPrice"))
        item = DiscountItem(
            store=self.store_name,
            product_name=name,
            brand=brand,
            description=self.clean(o.get("detailDescription"))[:300] or None,
            category=o.get("_category"),
            price=price,
            original_price=self.parse_price(o.get("formattedOldPrice")),
            discount_percent=o.get("discount") or None,
            loyalty_price=loyalty if loyalty and loyalty < price else None,
            pack_size=self.clean(o.get("unit")) or None,
            unit_price=self.clean(o.get("formattedBasePrice") or o.get("basePrice")).strip("()") or None,
            valid_from=o.get("salesFrom") or o.get("dateFrom"),
            valid_to=o.get("salesTo") or o.get("dateTo"),
            product_url=OFFERS_URL,
            image_url=o.get("listImage") or None,
        )
        if item.loyalty_price:
            item.loyalty_label = "Kaufland Card"
        item.finalize_discount()
        return item


def nearest_by_plz(stores: list, plz: str, key: str) -> Optional[dict]:
    """Closest store by postcode: same postcode first, then same region (first
    digits), then numeric distance. Good enough without geocoding."""
    try:
        target = int(plz)
    except ValueError:
        return None
    best, best_score = None, None
    for s in stores:
        if not isinstance(s, dict):
            continue
        pc = str(s.get(key) or "")
        if not pc.isdigit():
            continue
        shared = next((i for i in range(5) if i >= len(pc) or pc[i] != plz[i]), 5)
        score = (-shared, abs(int(pc) - target))
        if best_score is None or score < best_score:
            best, best_score = s, score
    return best


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    s = KauflandScraper("12487")
    res = asyncio.run(s.fetch_offers())
    print(s.location, len(res))
    for it in res[:15]:
        print(f"{it.price:6.2f}  {it.brand or '':18} {it.product_name}  ({it.category})")
