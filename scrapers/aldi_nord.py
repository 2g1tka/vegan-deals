"""
Aldi Nord scraper.

https://www.aldi-nord.de/angebote.html is a Next.js page; all offers of the
current and next week are embedded in __NEXT_DATA__ under
props.pageProps.apiData -> [["OFFER_GET", {"res": {"algoliaDataMap": {...}}}]].
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Optional

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable

logger = logging.getLogger(__name__)

BASE = "https://www.aldi-nord.de"
OFFERS_URL = f"{BASE}/angebote.html"


class AldiNordScraper(BaseScraper):
    store_id = "aldi_nord"
    store_name = "Aldi Nord"

    async def fetch_offers(self) -> list[DiscountItem]:
        async with self.client(headers={"Accept": "text/html"}) as client:
            html = (await self.get(client, OFFERS_URL)).text
        offers = self.extract_offers(html)
        if offers is None:
            raise StoreUnavailable("offer data not found in aldi-nord.de page (layout changed?)")
        self.offers_scanned = len(offers)
        return [it for it in (self._map(o) for o in offers) if it]

    @staticmethod
    def extract_offers(html: str) -> Optional[list[dict]]:
        m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.+?)</script>', html, re.S)
        if not m:
            return None
        try:
            api = json.loads(m.group(1))["props"]["pageProps"]["apiData"]
            if isinstance(api, str):
                api = json.loads(api)
        except (ValueError, KeyError, TypeError):
            return None
        entries = api.items() if isinstance(api, dict) else api
        for entry in entries:
            if isinstance(entry, (list, tuple)) and len(entry) > 1 and entry[0] == "OFFER_GET":
                data_map = (entry[1] or {}).get("res", {}).get("algoliaDataMap")
                if isinstance(data_map, dict):
                    return [o for o in data_map.values() if isinstance(o, dict)]
        return None

    def _map(self, o: dict) -> Optional[DiscountItem]:
        name = self.clean(o.get("name"))
        current = o.get("currentPrice") if isinstance(o.get("currentPrice"), dict) else {}
        promos = [p for p in o.get("promotionPrices") or [] if isinstance(p, dict)]
        promo = promos[0] if promos else {}
        price = self.parse_price(promo.get("priceValue")) or self.parse_price(current.get("priceValue"))
        if not name or not price:
            return None

        regular = self.parse_price(current.get("priceValue"))
        base = (promo.get("basePrice") or current.get("basePrice") or [None])[0]
        unit_price = None
        if isinstance(base, dict) and base.get("basePriceValue"):
            unit_price = f"1 {base.get('basePriceScale', '')} = {_eur(base['basePriceValue'])}".replace("  ", " ")

        image = next((a.get("url") for a in o.get("assets") or []
                      if isinstance(a, dict) and a.get("url")), None)
        hier = o.get("hierarchicalCategories") or {}
        category = (hier.get("lvl0") or [None])[0] if isinstance(hier, dict) else None
        slug = o.get("productSlug")

        item = DiscountItem(
            store=self.store_name,
            product_name=name,
            brand=self.nice_brand(o.get("brandName")),
            description=self.clean(o.get("shortDescription"))[:300] or None,
            category=category,
            price=price,
            original_price=regular if regular and regular > price else None,
            pack_size=self.clean(o.get("salesUnit")) or None,
            unit_price=unit_price,
            valid_from=promo.get("validFromLocalDate"),
            valid_to=promo.get("validUntilLocalDate"),
            product_url=f"{BASE}/produkt/{slug}.html" if slug else OFFERS_URL,
            image_url=image,
        )
        item.finalize_discount()
        return item


def _eur(value: Any) -> str:
    try:
        return f"{float(value):.2f} €".replace(".", ",")
    except (TypeError, ValueError):
        return str(value)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for it in asyncio.run(AldiNordScraper("12487").fetch_offers())[:20]:
        print(f"{it.price:6.2f}  {it.brand or '':20} {it.product_name}  [{it.valid_from}..{it.valid_to}]")
