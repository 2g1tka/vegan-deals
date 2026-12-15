"""
REWE scraper.

REWE offers are market specific:
1. /api/wksmarketsearch?searchTerm=<PLZ> -> markets near the postcode (wwIdent)
2. /angebote/<wwIdent>/ -> redirects to the market's offer page. It contains a
   placeholder per offer: <div class="sos-offer" data-offer-nan=.. data-offer-week=..>
3. The page fills those placeholders by POSTing them to /api/frontend-includes
   (namespace "cor", name "offer-tile-by-nan"), which returns rendered tile HTML.
   We do the same in batches.
Falls back to the national offers page if no market is found.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Optional

from bs4 import BeautifulSoup

from models import DiscountItem
from scrapers.base import BaseScraper, StoreUnavailable, iso_week_range

logger = logging.getLogger(__name__)

BASE = "https://www.rewe.de"
MARKET_SEARCH_URL = f"{BASE}/api/wksmarketsearch"
NATIONAL_URL = f"{BASE}/angebote/nationale-angebote/"
INCLUDES_URL = f"{BASE}/api/frontend-includes"
BATCH_SIZE = 40

CATEGORY_NAMES = {
    "obst-und-gemuese": "Obst & Gemüse",
    "kuehlung": "Kühlregal",
    "tiefkuehl": "Tiefkühl",
    "fruehstueck": "Frühstück",
    "kochen-und-backen": "Kochen & Backen",
    "suesses-und-salziges": "Süßes & Salziges",
    "alkoholfreie-getraenke": "Getränke",
    "wein-und-spirituosen": "Wein & Spirituosen",
    "bier": "Bier",
    "drogerie": "Drogerie",
    "tier": "Tierbedarf",
    "freizeit-und-mode": "Freizeit & Mode",
    "bedientheke": "Bedientheke",
}


class REWEScraper(BaseScraper):
    store_id = "rewe"
    store_name = "REWE"

    async def fetch_offers(self) -> list[DiscountItem]:
        async with self.client() as client:
            market = await self._find_market(client)
            if market:
                url = f"{BASE}/angebote/{market['wwIdent']}/"
                self.location = f"{market.get('name', 'REWE')}, {market.get('street', '')}".strip(", ")
            else:
                url = NATIONAL_URL
                self.location = "Nationale Angebote"
            page = await self.get(client, url)
            page_url = str(page.url)
            placeholders = self.parse_placeholders(page.text)
            if not placeholders:
                raise StoreUnavailable("no offers on rewe.de page (layout changed?)")
            self.offers_scanned = len(placeholders)

            items: list[DiscountItem] = []
            pending = []
            for ph in placeholders:
                if ph["html"]:  # first tiles are server-rendered already
                    item = self.parse_tile(ph["html"], ph)
                    if item:
                        items.append(item)
                else:
                    pending.append(ph)
            for i in range(0, len(pending), BATCH_SIZE):
                batch = pending[i:i + BATCH_SIZE]
                items.extend(await self._render_batch(client, batch, page_url))
                await self.pause()
        return items

    async def _find_market(self, client) -> Optional[dict]:
        try:
            resp = await self.get(client, MARKET_SEARCH_URL, params={"searchTerm": self.plz})
            markets = resp.json().get("markets") or []
        except (StoreUnavailable, ValueError, AttributeError) as e:
            logger.warning("[REWE] market search failed (%s), using national offers", e)
            return None
        markets = [m for m in markets if not (m.get("category") or {}).get("isWarehouse")]
        exact = [m for m in markets if m.get("zipCode") == self.plz]
        return (exact or markets or [None])[0]

    @staticmethod
    def parse_placeholders(html: str) -> list[dict]:
        soup = BeautifulSoup(html, "html.parser")
        out, seen = [], set()
        for el in soup.select("div.sos-offer[data-offer-nan]"):
            nan = el.get("data-offer-nan")
            if not nan or nan in seen:
                continue
            seen.add(nan)
            article = el.select_one("article.cor-offer-renderer-tile")
            out.append({
                "nan": nan,
                "week": el.get("data-offer-week", ""),
                "category": el.get("data-category", ""),
                "wwIdent": el.get("data-offer-wwident", ""),
                "arrow": el.get("data-cross-out-price-arrow-style", "false"),
                "html": str(article) if article else None,
            })
        return out

    async def _render_batch(self, client, batch: list[dict], page_url: str) -> list[DiscountItem]:
        body = [{
            "id": str(i),
            "namespace": "cor",
            "name": "offer-tile-by-nan",
            "params": {
                "nan": ph["nan"],
                "wwIdent": ph["wwIdent"],
                "showDuration": "auto",
                "enableDetailDeeplink": "true",
                "week": ph["week"],
                "crossOutPriceArrowStyle": ph["arrow"],
            },
        } for i, ph in enumerate(batch)]
        try:
            resp = await self.request(client, "POST", INCLUDES_URL, json=body, headers={
                "Accept": "application/json", "Rd-Client-Href": page_url})
            results = resp.json()
        except (StoreUnavailable, ValueError) as e:
            logger.warning("[REWE] tile batch failed: %s", e)
            return []
        items = []
        for res in results if isinstance(results, list) else []:
            try:
                ph = batch[int(res.get("id"))]
            except (TypeError, ValueError, IndexError):
                continue
            if res.get("content"):
                item = self.parse_tile(res["content"], ph)
                if item:
                    items.append(item)
        return items

    def parse_tile(self, html: str, ph: dict) -> Optional[DiscountItem]:
        soup = BeautifulSoup(html, "html.parser")
        link = soup.select_one(".cor-offer-information__title-link")
        name = self.clean(link.get("data-offer-title") or link.get_text()) if link else ""
        price_el = soup.select_one(".cor-offer-price__tag-price")
        price = self.parse_price(price_el.get_text()) if price_el else None
        if not name or not price:
            return None

        old_el = soup.select_one(".cor-offer-price__tag-label s, .cor-offer-price-arrow__old s")
        extras = [self.clean(s.get_text()) for s in soup.select(".cor-offer-information__additional")]
        extras = [e for e in extras if e]
        unit = next((e for e in extras if re.search(r"\(1\s*\w+\s*=", e)), None)
        pack = next((e for e in extras if re.match(r"je\b", e)), None)
        desc = ", ".join(e for e in extras if e not in (unit, pack)) or None
        bonus = soup.select_one(".cor-loyalty-badge")
        bonus_txt = self.clean(bonus.get_text()) if bonus else ""
        img = soup.select_one("img[data-src], img[src]")
        brand, short = self.split_brand(name)

        valid_from = valid_to = None
        wm = re.match(r"(\d{4})/(\d{1,2})", ph.get("week", ""))
        if wm:
            valid_from, valid_to = iso_week_range(int(wm.group(1)), int(wm.group(2)))

        item = DiscountItem(
            store=self.store_name,
            product_name=name,
            brand=self.nice_brand(brand),
            description=desc,
            category=CATEGORY_NAMES.get(ph.get("category", ""), None),
            price=price,
            original_price=self.parse_price(old_el.get_text()) if old_el else None,
            loyalty_label=f"+{bonus_txt} REWE Bonus" if bonus_txt else None,
            pack_size=pack,
            unit_price=unit.strip("(), ") if unit else None,
            valid_from=valid_from,
            valid_to=valid_to,
            product_url=f"{BASE}/angebote/",
            image_url=(img.get("data-src") or img.get("src")) if img else None,
        )
        item.finalize_discount()
        return item


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    s = REWEScraper("12487")
    res = asyncio.run(s.fetch_offers())
    print(s.location, s.offers_scanned, len(res))
    for it in res[:15]:
        print(f"{it.price:6.2f} {it.original_price or '':>6}  {it.product_name} | {it.description} | {it.loyalty_label}")
