"""
Lidl scraper.

Lidl does not publish its weekly *food* offers as structured data: the online
leaflet (endpoints.leaflets.schwarz) only links non-food items, food pages are
images. What lidl.de does expose is its storefront search API

    GET https://www.lidl.de/q/api/search?q=<term>&offset=..&fetchsize=..

which covers the online shop plus in-store food that is currently promoted
("nur in der Filiale"). We query it for plant-based terms and keep only
food / drink items that carry a real discount (crossed-out price), so the
result is deals rather than the regular assortment.

Debug against the live API:  python -m scrapers.lidl
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable

logger = logging.getLogger(__name__)

BASE = "https://www.lidl.de"
SEARCH_URL = f"{BASE}/q/api/search"
SEARCH_PARAMS = {"locale": "de_DE", "assortment": "DE", "version": "v2.0.0"}
# ("vemondo" redirects to an HTML brand page, so it is not usable here)
SEARCH_TERMS = ["vegan", "pflanzlich", "haferdrink", "sojadrink", "tofu", "veggie"]
FETCH_SIZE = 48
MAX_PAGES = 2

# Search results include kitchenware, garden items etc. Keep consumables only.
FOOD_CATEGORY_PREFIXES = ("food", "kategorien/weinwelt", "kategorien/spirituosen", "kategorien/lebensmittel")


class LidlScraper(BaseScraper):
    store_id = "lidl"
    store_name = "Lidl"
    # The search API rate-limits with HTTP 401 after a few quick requests.
    request_delay = 2.0
    retry_backoff = 6.0

    async def fetch_offers(self) -> list[DiscountItem]:
        seen: set[str] = set()
        items: list[DiscountItem] = []
        failures = 0
        async with self.client(headers={"Accept": "application/json", "Referer": BASE + "/"}) as client:
            for term in SEARCH_TERMS:
                try:
                    raw = await self._search(client, term)
                except StoreUnavailable as e:
                    failures += 1
                    logger.warning("[Lidl] search %r failed: %s", term, e)
                    if not items and failures >= 2:
                        # Lidl throttles with HTTP 401 – back off instead of
                        # hammering every remaining search term.
                        break
                    continue
                for data in raw:
                    key = str(data.get("productId") or data.get("canonicalUrl") or data.get("fullTitle"))
                    if key in seen:
                        continue
                    seen.add(key)
                    self.offers_scanned += 1
                    item = self._map(data)
                    if item:
                        items.append(item)
        if failures and not items and not self.offers_scanned:
            raise StoreUnavailable("Lidl's search API is rate-limiting requests right now (HTTP 401)")
        return items

    async def _search(self, client, term: str) -> list[dict]:
        out: list[dict] = []
        offset = 0
        for _ in range(MAX_PAGES):
            params = {"q": term, "offset": offset, "fetchsize": FETCH_SIZE, **SEARCH_PARAMS}
            resp = await self.get(client, SEARCH_URL, params=params)
            await self.pause()
            if "json" not in resp.headers.get("content-type", ""):
                break  # some terms redirect to an HTML brand page
            data = resp.json()
            page = [i.get("gridbox", {}).get("data") for i in data.get("items") or []]
            page = [p for p in page if isinstance(p, dict)]
            out.extend(page)
            offset += FETCH_SIZE
            total = data.get("numFound")
            if not page or not isinstance(total, int) or offset >= total:
                break
        return out

    def _map(self, data: dict) -> Optional[DiscountItem]:
        category = str(data.get("category") or "")
        if not category.lower().startswith(FOOD_CATEGORY_PREFIXES):
            return None
        price_obj = data.get("price") if isinstance(data.get("price"), dict) else {}
        price = self.parse_price(price_obj.get("price"))
        discount = price_obj.get("discount") if isinstance(price_obj.get("discount"), dict) else {}
        original = self.parse_price(discount.get("deletedPrice")) or self.parse_price(price_obj.get("oldPrice"))
        if not price or not original or original <= price:
            return None  # regular assortment price, not a deal

        name = self.clean(data.get("fullTitle") or data.get("title"))
        brand = data.get("brand", {}).get("name") if isinstance(data.get("brand"), dict) else None
        brand = self.clean(brand)
        if brand and name.upper().startswith(brand.upper() + " "):
            name = name[len(brand):].strip()
        elif not brand:
            brand, name = self.split_brand(name)
        keyfacts = data.get("keyfacts") if isinstance(data.get("keyfacts"), dict) else {}
        pct = discount.get("percentageDiscount")
        base = price_obj.get("basePrice")
        packaging = price_obj.get("packaging") if isinstance(price_obj.get("packaging"), dict) else {}
        url = data.get("canonicalUrl")

        item = DiscountItem(
            store=self.store_name,
            product_name=name,
            brand=self.nice_brand(brand),
            description=self.clean(keyfacts.get("description"))[:300] or None,
            category=(keyfacts.get("wonCategoryPrimary") or category).split("/")[-1] or None,
            price=price,
            original_price=original,
            discount_percent=int(pct) if isinstance(pct, (int, float)) and pct > 0 else None,
            loyalty_price=self._lidl_plus_price(data, price),
            pack_size=self.clean(packaging.get("text")) or None,
            unit_price=self.clean(base.get("text")) if isinstance(base, dict) else None,
            valid_to=_iso(data.get("storeEndDate")),
            product_url=(BASE + url) if isinstance(url, str) and url.startswith("/") else url,
            image_url=data.get("image") if isinstance(data.get("image"), str) else None,
        )
        if item.loyalty_price:
            item.loyalty_label = "Lidl Plus"
        item.finalize_discount()
        return item

    def _lidl_plus_price(self, data: dict, regular: float) -> Optional[float]:
        for entry in data.get("lidlPlus") or []:
            if isinstance(entry, dict):
                cand = self.parse_price(_dig(entry, "price", "price") or entry.get("price"))
                if cand and cand < regular:
                    return cand
        return None


def _dig(obj: Any, *keys: str) -> Any:
    for k in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(k)
    return obj


def _iso(value: Any) -> Optional[str]:
    s = str(value or "")
    return s[:10] if len(s) >= 10 and s[4] == "-" else None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    found = asyncio.run(LidlScraper("12487").fetch_offers())
    for it in found:
        print(f"{it.price:6.2f} (statt {it.original_price})  {it.product_name}")
    print(len(found), "discounted food/drink items")
