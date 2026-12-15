"""
Penny scraper.

https://www.penny.de/angebote embeds one schema.org OfferCatalog (JSON-LD) per
category with name, short description, price, image, URL and validity of
every offer. It lacks the regular price and app prices, so `enrich()` fetches
the product page of the *vegan matches only* and reads UVP / Angebotspreis /
App-Preis from its price bubble. (The product page text is never used for
matching: it contains recipe teasers like "Rezept Vegan ...".)
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Optional

from bs4 import BeautifulSoup

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable, iter_json_ld

logger = logging.getLogger(__name__)

BASE = "https://www.penny.de"
OFFERS_URL = f"{BASE}/angebote"
DETAIL_CONCURRENCY = 3


class PennyScraper(BaseScraper):
    store_id = "penny"
    store_name = "Penny"

    async def fetch_offers(self) -> list[DiscountItem]:
        async with self.client(headers={"Accept": "text/html"}) as client:
            html = (await self.get(client, OFFERS_URL)).text
        items = self.parse_catalogs(html)
        if not items:
            raise StoreUnavailable("no offer catalog found on penny.de (layout changed?)")
        self.offers_scanned = len(items)
        return items

    def parse_catalogs(self, html: str) -> list[DiscountItem]:
        items, seen = [], set()
        for obj in iter_json_ld(html):
            if obj.get("@type") != "OfferCatalog":
                continue
            category = self.clean(obj.get("name")) or None
            for entry in obj.get("itemListElement") or []:
                product = entry.get("item") if isinstance(entry, dict) else None
                if not isinstance(product, dict):
                    continue
                url = product.get("url") or product.get("@id", "").split("#")[0]
                if url in seen:
                    continue
                seen.add(url)
                item = self._map(product, url, category)
                if item:
                    items.append(item)
        return items

    def _map(self, p: dict, url: str, category: Optional[str]) -> Optional[DiscountItem]:
        offer = p.get("offers") if isinstance(p.get("offers"), dict) else {}
        price = self.parse_price(offer.get("price"))
        full_name = self.clean(p.get("name")).rstrip("*")
        if not full_name or not price:
            return None
        brand, name = self.split_brand(full_name)
        desc = self.clean(p.get("description"))
        unit = re.search(r"\(?(1\s*(?:kg|l|g|ml|stück|st\.)\s*=\s*[\d.,]+\s*€?)\)?", desc, re.I)
        pack = re.sub(r"\s*\(1\s*\w+\s*=.*?\)", "", desc).strip() or None
        return DiscountItem(
            store=self.store_name,
            product_name=name,
            brand=self.nice_brand(brand),
            description=pack,
            category=category,
            price=price,
            pack_size=pack,
            unit_price=unit.group(1) if unit else None,
            valid_from=offer.get("validFrom"),
            valid_to=offer.get("validThrough") or offer.get("priceValidUntil"),
            product_url=url or OFFERS_URL,
            image_url=p.get("image") if isinstance(p.get("image"), str) else None,
        )

    # ------------------------------------------------------------ enrichment
    async def enrich(self, items: list[DiscountItem]) -> None:
        sem = asyncio.Semaphore(DETAIL_CONCURRENCY)
        async with self.client(headers={"Accept": "text/html"}) as client:
            async def one(item: DiscountItem) -> None:
                if not item.product_url or item.product_url == OFFERS_URL:
                    return
                async with sem:
                    try:
                        html = (await self.get(client, item.product_url)).text
                    except StoreUnavailable as e:
                        logger.warning("[Penny] detail page failed for %s: %s", item.product_name, e)
                        return
                    finally:
                        await self.pause()
                self.apply_detail_prices(item, html)

            await asyncio.gather(*(one(it) for it in items))

    def apply_detail_prices(self, item: DiscountItem, html: str) -> None:
        soup = BeautifulSoup(html, "html.parser")
        bubble = soup.select_one(".detail-block__bubble")
        if not bubble:
            return
        text = bubble.get_text(" ", strip=True)
        offer = re.search(r"Angebotspreis\s*([\d.,]+)", text)
        uvp = re.search(r"(?:UVP|Preisempfehlung|statt|Vorher)\D{0,40}?([\d]+[.,]\d{2})", text)
        app = re.search(r"App-?preis\s*([\d.,]+)", text, re.I)
        if offer:
            item.price = self.parse_price(offer.group(1)) or item.price
        if uvp:
            item.original_price = self.parse_price(uvp.group(1))
        if app:
            app_price = self.parse_price(app.group(1))
            if app_price and app_price < item.price:
                item.loyalty_price, item.loyalty_label = app_price, "PENNY App"
            elif app_price and not offer:  # app-only offer
                item.price, item.loyalty_label = app_price, "nur mit PENNY App"
        badge = soup.select_one(".detail-block__badges .badge.t-bg--red")
        pct = re.search(r"-\s?(\d{1,2})\s?%", badge.get_text()) if badge else None
        if pct:
            item.discount_percent = int(pct.group(1))
        item.finalize_discount()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    s = PennyScraper("12487")
    res = asyncio.run(s.fetch_offers())
    print(len(res))
    asyncio.run(s.enrich(res[:3]))
    for it in res[:12]:
        print(f"{it.price:6.2f} {it.original_price or '':>6} {it.loyalty_price or '':>5} {it.brand or '':12} "
              f"{it.product_name} | {it.pack_size} | {it.unit_price} | {it.category}")
