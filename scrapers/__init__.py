"""Store scrapers. Each returns all current offers; vegan filtering happens in main.py."""

from scrapers.aldi_nord import AldiNordScraper
from scrapers.base import BaseScraper, StoreBlocked, StoreUnavailable
from scrapers.kaufland import KauflandScraper
from scrapers.lidl import LidlScraper
from scrapers.netto import NettoScraper
from scrapers.penny import PennyScraper
from scrapers.rewe import REWEScraper

ALL_SCRAPERS = [
    LidlScraper,
    AldiNordScraper,
    REWEScraper,
    KauflandScraper,
    PennyScraper,
    NettoScraper,
]

__all__ = [
    "ALL_SCRAPERS",
    "BaseScraper",
    "StoreBlocked",
    "StoreUnavailable",
    "AldiNordScraper",
    "KauflandScraper",
    "LidlScraper",
    "NettoScraper",
    "PennyScraper",
    "REWEScraper",
]
