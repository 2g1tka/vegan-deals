"""Store scrapers. Each returns all current offers; vegan filtering happens in main.py."""

from scrapers.aldi_nord import AldiNordScraper
from scrapers.biocompany import BioCompanyScraper
from scrapers.budni import BudniScraper
from scrapers.base import BaseScraper, StoreBlocked, StoreUnavailable
from scrapers.edeka import EdekaScraper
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
    EdekaScraper,
    BioCompanyScraper,
    BudniScraper,
]

__all__ = [
    "ALL_SCRAPERS",
    "BaseScraper",
    "StoreBlocked",
    "StoreUnavailable",
    "AldiNordScraper",
    "BioCompanyScraper",
    "BudniScraper",
    "EdekaScraper",
    "KauflandScraper",
    "LidlScraper",
    "NettoScraper",
    "PennyScraper",
    "REWEScraper",
]
