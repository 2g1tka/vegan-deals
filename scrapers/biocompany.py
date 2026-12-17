"""
Bio Company scraper.

https://angebote.biocompany.de/ renders the offers as plain HTML cards
(div.modOfferCard) with manufacturer, title, regular and sale price, discount
and the store's own diet tags ("Vegan", "Laktosefrei", ...).

The page shows the 48 offers with the biggest discounts. More are loaded
through /widgets/ and ?category= URLs, which the site's robots.txt asks
crawlers not to use, so we stick to the main page.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import date
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable

logger = logging.getLogger(__name__)

OFFERS_URL = "https://angebote.biocompany.de/"
VALIDITY_RX = re.compile(
    r"gültig\s+vom\s+(\d{1,2})\.(\d{1,2})\.(\d{4})?\s*bis\s+(\d{1,2})\.(\d{1,2})\.(\d{4})?", re.I)


class BioCompanyScraper(BaseScraper):
    store_id = "biocompany"
    store_name = "Bio Company"

    async def fetch_offers(self) -> list[DiscountItem]:
        async with self.client(headers={"Accept": "text/html"}) as client:
            html = (await self.get(client, OFFERS_URL)).text
        items = self.parse_page(html)
        if not items:
            raise StoreUnavailable("no offers on angebote.biocompany.de (layout changed?)")
        return items

    def parse_page(self, html: str, today: Optional[date] = None) -> list[DiscountItem]:
        soup = BeautifulSoup(html, "html.parser")
        valid_from, valid_to = self.validity(soup.get_text(" "), today or date.today())
        items = []
        cards = soup.select("div.modOfferCard")
        self.offers_scanned = len(cards)  # includes "Tagespreis" cards without a price
        for card in cards:
            item = self.parse_card(card, valid_from, valid_to)
            if item:
                items.append(item)
        return items

    @staticmethod
    def validity(text: str, today: date) -> tuple[Optional[str], Optional[str]]:
        """'gültig vom 17.12. bis 06.01.2027' -> ('2026-12-17', '2027-01-06')."""
        m = VALIDITY_RX.search(text)
        if not m:
            return None, None
        d1, m1, y1, d2, m2, y2 = m.groups()
        wraps = int(m1) > int(m2)  # e.g. 29.12. bis 03.01.
        if y1:
            from_year = int(y1)
        elif y2:
            from_year = int(y2) - 1 if wraps else int(y2)
        else:  # no years at all: the start is close to today
            from_year = today.year - 1 if int(m1) - today.month > 6 else today.year
        to_year = int(y2) if y2 else from_year + (1 if wraps else 0)
        try:
            return (date(from_year, int(m1), int(d1)).isoformat(),
                    date(to_year, int(m2), int(d2)).isoformat())
        except ValueError:
            return None, None

    def parse_card(self, card, valid_from, valid_to) -> Optional[DiscountItem]:
        def text(sel: str) -> str:
            el = card.select_one(sel)
            return self.clean(el.get_text(" ", strip=True)) if el else ""

        name = text(".offerCardTitle")
        sale = card.select_one(".offerPriceSale")
        price = self.parse_price(sale.get_text("", strip=True)) if sale else None
        if not name or not price:
            return None
        maker = text(".offerCardManufacturer")
        tags = [self.clean(t.get_text()) for t in card.select(".offerCardTag")]
        variant = text(".offerCardVariantNote")
        # The store's own "Vegan" tag goes into the description, where the matcher sees it.
        desc = ", ".join(p for p in (variant, "vegan" if "Vegan" in tags else "") if p) or None
        discount = re.search(r"(\d+)", text(".offerCardDiscount"))
        img = card.select_one("img.offerCardImage")

        item = DiscountItem(
            store=self.store_name,
            product_name=name,
            brand=self.nice_brand(maker),
            description=desc,
            # Loose fruit and vegetables are the only offers without a maker.
            category=None if maker else "Obst & Gemüse",
            price=price,
            original_price=self.parse_price(text(".offerPriceRegular")),
            discount_percent=int(discount.group(1)) if discount else None,
            pack_size=text(".offerCardUnit") or None,
            unit_price=text(".offerCardBasePrice") or None,
            valid_from=valid_from,
            valid_to=valid_to,
            product_url=OFFERS_URL,
            image_url=urljoin(OFFERS_URL, img["src"]) if img and img.get("src") else None,
        )
        item.finalize_discount()
        return item


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    s = BioCompanyScraper("12487")
    res = asyncio.run(s.fetch_offers())
    print(s.offers_scanned, len(res))
    for it in res[:15]:
        print(f"{it.price:6.2f} {it.original_price or '':>6} {it.discount_percent or '':>3}%  "
              f"{it.brand} | {it.product_name} | {it.description} | {it.pack_size} | {it.valid_to}")
