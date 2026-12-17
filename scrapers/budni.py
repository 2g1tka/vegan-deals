"""
Budni scraper.

budni.de is a Next.js site. Its offer pages load their data from the site's
own API proxy (www.budni.de/api/...), the same endpoints the browser uses:

  /api/markets/api/v1/markets                                    -> all stores
  /api/products/api/v1/offers/calendar-week/<w>/week-deal?marketId=..&page=N
  /api/products/api/v1/offers/calendar-week/<w>/weekend-deal?marketId=..
  /api/products/api/v1/offers/calendar-week/<w>/happy-deal?marketId=..

The endpoints answer HTTP 204 when there are no offers of that kind. Offers
are almost identical for all stores ("BU Alle"), so we pick the store whose
postcode is closest to ours.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import date
from typing import Any, Optional

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable

logger = logging.getLogger(__name__)

BASE = "https://www.budni.de"
API = f"{BASE}/api/products/api/v1/offers/calendar-week"
MARKETS_URL = f"{BASE}/api/markets/api/v1/markets"
DEFAULT_MARKET = 410275  # the store the website uses before you pick one
MAX_PAGES = 15  # 24 offers per page; a week has ~130

CATEGORY_NAMES = {
    "01": "Make-up & Kosmetik",
    "02": "Körperpflege",
    "03": "Haare",
    "04": "Lebensmittel & Getränke",
    "05": "Gesundheit",
    "06": "Baby & Kind",
    "07": "Tierbedarf",
    "08": "Haushalt & Reinigung",
    "09": "Papier & Hygiene",
}


class BudniScraper(BaseScraper):
    store_id = "budni"
    store_name = "Budni"

    async def fetch_offers(self) -> list[DiscountItem]:
        week = date.today().isocalendar().week
        raw: list[dict] = []
        async with self.client(headers={"Accept": "application/json"}) as client:
            market_id = await self._find_market(client)
            for page in range(1, MAX_PAGES + 1):
                data = await self._json(client, f"{API}/{week}/week-deal",
                                        {"marketId": market_id, "page": page})
                rows = self._rows(data)
                raw += rows
                if not rows or not isinstance(data, dict):
                    break
                if page * (data.get("pageSize") or len(rows)) >= (data.get("total") or 0):
                    break
                await self.pause()
            for kind in ("weekend-deal", "happy-deal"):
                try:
                    raw += self._rows(await self._json(client, f"{API}/{week}/{kind}",
                                                       {"marketId": market_id}))
                except StoreUnavailable as e:  # extras; the weekly offers are what matter
                    logger.info("[Budni] %s: %s", kind, e)

        items, seen = [], set()
        for p in raw:
            key = p.get("articleId")
            if key in seen:
                continue
            seen.add(key)
            item = self.map_product(p)
            if item:
                items.append(item)
        if not items:
            raise StoreUnavailable(f"no offers from budni.de for week {week}")
        self.offers_scanned = len(items)
        return items

    async def _json(self, client, url: str, params: dict) -> Any:
        resp = await self.get(client, url, params=params)
        if resp.status_code == 204 or not resp.content:
            return None
        try:
            return resp.json()
        except ValueError:
            raise StoreUnavailable("budni.de returned something that is not JSON")

    @staticmethod
    def _rows(data: Any) -> list[dict]:
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
        if isinstance(data, dict):
            if "articleId" in data:  # a single deal
                return [data]
            return [r for r in data.get("data") or [] if isinstance(r, dict)]
        return []

    async def _find_market(self, client) -> int:
        try:
            markets = self._rows(await self._json(client, MARKETS_URL, {}))
        except StoreUnavailable as e:
            logger.warning("[Budni] store list failed (%s), using the default store", e)
            return DEFAULT_MARKET
        best = self.closest_market(markets, self.plz)
        return best["id"] if best else DEFAULT_MARKET

    @staticmethod
    def closest_market(markets: list[dict], plz: str) -> Optional[dict]:
        """Store whose postcode shares the longest prefix with `plz`, then the
        numerically closest one. Rough, but offers barely differ between stores."""
        def key(m):
            z = str((m.get("contact") or {}).get("zip") or "")
            prefix = 0
            for a, b in zip(z, plz):
                if a != b:
                    break
                prefix += 1
            dist = abs(int(z) - int(plz)) if z.isdigit() else 10**6
            return (-prefix, dist)
        candidates = [m for m in markets if m.get("id") and not m.get("reopenDate")]
        return min(candidates, key=key) if candidates else None

    def map_product(self, p: dict) -> Optional[DiscountItem]:
        name = self.clean(p.get("name"))
        info = p.get("discountInfo") or {}
        offer = next((o for o in p.get("offers") or [] if isinstance(o, dict)), {})
        price_c = info.get("discountPriceInCents") or offer.get("discountPriceInCents")
        if not name or not price_c:
            return None
        regular_c = p.get("priceInCents") or info.get("manufacturerRecommendationRetailPriceInCents")
        discount = re.search(r"(\d+)\s*%", info.get("discountText") or offer.get("discountText") or "")
        unit = p.get("unitInfo") or {}
        image = p.get("image") or {}

        item = DiscountItem(
            store=self.store_name,
            product_name=name,
            brand=self.nice_brand(p.get("brand")),
            category=CATEGORY_NAMES.get(str(p.get("topLevelCategory") or "")),
            price=price_c / 100,
            original_price=regular_c / 100 if regular_c else None,
            discount_percent=int(discount.group(1)) if discount else None,
            pack_size=self.pack_size(unit.get("amount"), unit.get("measure")),
            unit_price=self.unit_price(unit.get("priceInCents"), unit.get("measure")),
            valid_from=offer.get("validFrom") or None,
            valid_to=offer.get("validTo") or None,
            product_url=f"{BASE}/sortiment/produkte/{p['articleId']}" if p.get("articleId") else None,
            image_url=f"{image['baseUri']}small.webp" if image.get("baseUri") else None,
        )
        item.finalize_discount()
        return item

    @staticmethod
    def pack_size(amount: Any, measure: Any) -> Optional[str]:
        if not isinstance(amount, (int, float)) or amount <= 0 or not measure:
            return None
        m = str(measure).upper()
        if m == "KG" and amount < 1:
            return f"{amount * 1000:g} g"
        if m == "L" and amount < 1:
            return f"{amount * 1000:g} ml"
        unit = {"KG": "kg", "L": "l", "ST": "Stück", "STK": "Stück"}.get(m, m.lower())
        return f"{amount:g} {unit}".replace(".", ",")

    @staticmethod
    def unit_price(cents: Any, measure: Any) -> Optional[str]:
        if not isinstance(cents, (int, float)) or cents <= 0 or not measure:
            return None
        unit = {"KG": "kg", "L": "l", "ST": "Stück", "STK": "Stück"}.get(str(measure).upper(),
                                                                       str(measure).lower())
        return f"1 {unit} = {cents / 100:.2f} €".replace(".", ",")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    s = BudniScraper("12487")
    res = asyncio.run(s.fetch_offers())
    print(s.offers_scanned, len(res))
    for it in res[:15]:
        print(f"{it.price:6.2f} {it.original_price or '':>6} {it.discount_percent or '':>3}%  "
              f"{it.brand} | {it.product_name} | {it.pack_size} | {it.unit_price} | {it.category}")
