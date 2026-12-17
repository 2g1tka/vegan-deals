"""
Configuration for the Vegan Deals Finder.

Vegan matching rules live in vegan_matcher.py; this file only holds runtime settings.
"""

from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent

# Default German postal code (Treptow, Berlin). Override on the command line.
DEFAULT_PLZ = "12487"

# Output
OUTPUT_DIR = PROJECT_DIR / "output"  # dated JSON/CSV archives (git-ignored)
PWA_DATA_FILE = PROJECT_DIR / "docs" / "data" / "deals.json"  # what the PWA loads

# HTTP
REQUEST_TIMEOUT = 30.0
REQUEST_RETRIES = 3
REQUEST_DELAY = 0.5  # seconds between requests to the same store
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Store ids -> display names. Order is the order shown in the app.
STORES = {
    "lidl": "Lidl",
    "aldi_nord": "Aldi Nord",
    "rewe": "REWE",
    "kaufland": "Kaufland",
    "penny": "Penny",
    "netto": "Netto",
    "edeka": "EDEKA",
    "biocompany": "Bio Company",
    "budni": "Budni",
}

# Official leaflet / offers pages. The app links to these when a store's
# offers could not be read automatically, so you can check them by hand.
LEAFLET_URLS = {
    "lidl": "https://www.lidl.de/c/online-prospekte/s10005610",
    "netto": "https://www.netto-online.de/angebote",
    "edeka": "https://www.edeka.de/angebote/",
    "biocompany": "https://angebote.biocompany.de/",
    "budni": "https://www.budni.de/sortiment/angebote",
}

# Which match tiers end up in the PWA. "produce" = fresh fruit & veg on offer.
EXPORT_TIERS = ("vegan", "veggie", "produce")
