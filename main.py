"""
Vegan Deals Finder - fetch weekly offers, keep the vegan / vegan-friendly ones,
write docs/data/deals.json for the PWA (plus dated JSON/CSV archives).

    python main.py                 # default PLZ from config.py
    python main.py 10115           # another postcode
    python main.py --stores rewe penny -v
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import logging
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Optional

from config import DEFAULT_PLZ, EXPORT_TIERS, LEAFLET_URLS, OUTPUT_DIR, PWA_DATA_FILE, STORES
from models import DiscountItem, StoreResult
from scrapers import ALL_SCRAPERS, BaseScraper, StoreBlocked, StoreUnavailable
from scrapers.base import iso_week_range
from vegan_matcher import TIER_RANK, filter_vegan

logger = logging.getLogger("vegan_deals")

SCHEMA_VERSION = 2
STORE_ORDER = {sid: i for i, sid in enumerate(STORES)}


async def run_store(scraper: BaseScraper) -> StoreResult:
    result = StoreResult(store_id=scraper.store_id, store=scraper.store_name)
    try:
        offers = await scraper.fetch_offers()
    except StoreBlocked as e:
        result.status, result.message = "blocked", str(e)
        return result
    except StoreUnavailable as e:
        result.status, result.message = "error", str(e)
        return result
    except Exception as e:  # a broken scraper must not take the others down
        logger.exception("[%s] unexpected error", scraper.store_name)
        result.status, result.message = "error", f"{type(e).__name__}: {e}"
        return result

    matches = dedupe(filter_vegan(offers, EXPORT_TIERS))
    if matches:
        try:
            await scraper.enrich(matches)
        except Exception as e:
            logger.warning("[%s] enrichment failed: %s", scraper.store_name, e)
    result.items = matches
    result.location = scraper.location
    result.offers_scanned = scraper.offers_scanned or len(offers)
    result.deals_found = len(matches)
    if not offers:
        result.status, result.message = "empty", "the store returned no offers"
    return result


def dedupe(items: Iterable[DiscountItem]) -> list[DiscountItem]:
    seen: set = set()
    out = []
    for it in items:
        key = (it.store, norm(f"{it.brand or ''} {it.product_name}"), it.price)
        if key not in seen:
            seen.add(key)
            out.append(it)
    return out


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", text.casefold()).strip()


def deal_id(store_id: str, item: DiscountItem) -> str:
    raw = f"{store_id}|{norm(item.brand or '')}|{norm(item.product_name)}|{norm(item.pack_size or '')}"
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def to_deal(store_id: str, item: DiscountItem) -> dict:
    tier, _, reason = (item.matched_vegan_tag or "").partition(":")
    deal = {
        "id": deal_id(store_id, item),
        "store_id": store_id,
        "store": item.store,
        "name": item.product_name,
        "brand": item.brand,
        "description": item.description if item.description != item.pack_size else None,
        "category": item.category,
        "price": item.price,
        "original_price": item.original_price,
        "discount_percent": item.discount_percent,
        "loyalty_price": item.loyalty_price,
        "loyalty_label": item.loyalty_label,
        "pack_size": item.pack_size,
        "unit_price": item.unit_price,
        "valid_from": item.valid_from,
        "valid_to": item.valid_to,
        "url": item.product_url,
        "image": item.image_url,
        "tier": item.tier or tier,
        "reason": reason or None,
    }
    return {k: v for k, v in deal.items() if v is not None}


def sort_key(deal: dict):
    return (-TIER_RANK.get(deal.get("tier", ""), 0), -(deal.get("discount_percent") or 0),
            STORE_ORDER.get(deal["store_id"], 99), deal["name"].casefold())


def load_previous(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if data.get("schema") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def still_valid(deal: dict, previous: dict, today: str) -> bool:
    """A deal from an earlier run is still worth showing: its end date has not
    passed, or it has none and the earlier run is less than a week old."""
    if deal.get("valid_to"):
        return deal["valid_to"] >= today
    try:
        generated = datetime.fromisoformat(previous.get("generated_at", "")).date()
    except ValueError:
        return False
    return (date.fromisoformat(today) - generated).days < 7


def build_payload(results: list[StoreResult], plz: str, previous: dict,
                  only_stores: Optional[list[str]] = None) -> dict:
    """Assemble deals.json. With `only_stores`, the other stores are copied
    unchanged from the previous file (partial refresh)."""
    today = date.today().isoformat()
    deals: list[dict] = []
    stores = []
    if only_stores:
        stores = [s for s in previous.get("stores", []) if s["store_id"] not in only_stores]
        deals = [d for d in previous.get("deals", []) if d.get("store_id") not in only_stores]
    for res in results:
        store_deals = [to_deal(res.store_id, it) for it in res.items]
        info = res.model_dump(mode="json", exclude={"items", "fetched_at"})
        if res.status in ("error", "blocked", "empty"):
            # Keep last run's deals for this store while they are still valid.
            carried = [d for d in previous.get("deals", [])
                       if d.get("store_id") == res.store_id and still_valid(d, previous, today)]
            if carried:
                store_deals = carried
                info["deals_found"] = len(carried)
                info["message"] = f"{res.message} - showing {len(carried)} deals from the previous update"
                info["stale"] = True
        deals.extend(store_deals)
        stores.append(info)

    for info in stores:
        info["leaflet_url"] = LEAFLET_URLS.get(info["store_id"])
    deals.sort(key=sort_key)
    stores.sort(key=lambda s: STORE_ORDER.get(s["store_id"], 99))
    by_tier = {t: sum(1 for d in deals if d.get("tier") == t) for t in TIER_RANK}
    year, week, _ = date.today().isocalendar()
    week_from, week_to = iso_week_range(year, week)
    return {
        "schema": SCHEMA_VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "postal_code": plz,
        "week": {"number": week, "from": week_from, "to": week_to},
        "summary": {"total": len(deals), "by_tier": by_tier},
        "stores": stores,
        "deals": deals,
    }


def write_outputs(payload: dict, pwa_file: Path, archive_dir: Optional[Path]) -> list[Path]:
    written = []
    pwa_file.parent.mkdir(parents=True, exist_ok=True)
    pwa_file.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    written.append(pwa_file)
    if archive_dir:
        archive_dir.mkdir(parents=True, exist_ok=True)
        stamp = date.today().isoformat()
        jpath = archive_dir / f"vegan_deals_{stamp}.json"
        jpath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        cpath = archive_dir / f"vegan_deals_{stamp}.csv"
        fields = ["store", "tier", "brand", "name", "price", "original_price", "discount_percent",
                  "loyalty_price", "loyalty_label", "pack_size", "unit_price", "valid_from",
                  "valid_to", "reason", "url"]
        with cpath.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(payload["deals"])
        written += [jpath, cpath]
    return written


def print_summary(payload: dict, written: list[Path]) -> None:
    icons = {"ok": "✓", "empty": "·", "blocked": "⛔", "error": "✗", "skipped": "–"}
    print("\n🌱 Vegan deals for PLZ", payload["postal_code"])
    print("=" * 64)
    for s in payload["stores"]:
        line = f" {icons.get(s['status'], '?')} {s['store']:<10} {s['deals_found']:>3} deals"
        line += f" from {s['offers_scanned']:>4} offers" if s["offers_scanned"] else ""
        if s.get("location"):
            line += f"  ({s['location']})"
        print(line)
        if s.get("message"):
            print(f"      {s['message']}")
    t = payload["summary"]["by_tier"]
    print("-" * 64)
    print(f"   {payload['summary']['total']} deals: {t['vegan']} vegan, {t['veggie']} vegan-friendly, "
          f"{t['produce']} fruit & veg")
    for path in written:
        print("   →", path)


async def main(plz: str = DEFAULT_PLZ, store_ids: Optional[list[str]] = None,
               archive: bool = True) -> dict:
    scrapers = [cls(plz) for cls in ALL_SCRAPERS if not store_ids or cls.store_id in store_ids]
    results = await asyncio.gather(*(run_store(s) for s in scrapers))
    previous = load_previous(PWA_DATA_FILE)
    if store_ids and previous.get("postal_code") != plz:
        previous = {}  # don't mix in stores from another postcode
    payload = build_payload(list(results), plz, previous, store_ids)
    written = write_outputs(payload, PWA_DATA_FILE, OUTPUT_DIR if archive else None)
    print_summary(payload, written)
    return payload


def cli() -> None:
    parser = argparse.ArgumentParser(description="Find vegan deals in German supermarkets")
    parser.add_argument("plz", nargs="?", default=DEFAULT_PLZ, help=f"5-digit postcode (default {DEFAULT_PLZ})")
    parser.add_argument("--stores", nargs="+", choices=list(STORES), help="only these stores")
    parser.add_argument("--no-archive", action="store_true", help="skip dated JSON/CSV in output/")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"\d{5}", args.plz):
        parser.error("postcode must have 5 digits, e.g. 10115")
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not args.verbose:
        logging.getLogger("httpx").setLevel(logging.WARNING)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    payload = asyncio.run(main(args.plz, args.stores, archive=not args.no_archive))
    if not any(s["status"] == "ok" for s in payload["stores"]):
        sys.exit(1)


if __name__ == "__main__":
    cli()
