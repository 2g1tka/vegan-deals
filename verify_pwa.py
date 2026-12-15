#!/usr/bin/env python3
"""Sanity-check the PWA in docs/ before deploying it to GitHub Pages.

    python verify_pwa.py      # exit code 0 = everything OK
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent / "docs"
DEAL_FIELDS = {"id", "store_id", "store", "name", "price", "tier"}
STORE_FIELDS = {"store_id", "store", "status"}

problems: list[str] = []


def check(ok: bool, label: str) -> bool:
    print(f"  {'✓' if ok else '✗'} {label}")
    if not ok:
        problems.append(label)
    return ok


def load_json(rel: str):
    try:
        return json.loads((DOCS / rel).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        check(False, f"{rel} is readable JSON ({e})")
        return None


def main() -> int:
    print("Files")
    for rel in ("index.html", "sw.js", "manifest.json", "data/deals.json"):
        check((DOCS / rel).is_file(), rel)

    print("Manifest")
    manifest = load_json("manifest.json") or {}
    for key in ("name", "short_name", "start_url", "display", "icons"):
        check(key in manifest, f"has '{key}'")
    check(not str(manifest.get("start_url", "")).startswith("/"),
          "start_url is relative (works under a GitHub Pages sub-path)")
    sizes = set()
    for icon in manifest.get("icons", []):
        check((DOCS / icon["src"]).is_file(), f"icon {icon['src']}")
        sizes.update(icon.get("sizes", "").split())
    check({"192x192", "512x512"} <= sizes, "192px and 512px icons (installability)")

    print("Service worker")
    sw = (DOCS / "sw.js").read_text(encoding="utf-8") if (DOCS / "sw.js").is_file() else ""
    shell = re.findall(r"'(\./[^']*)'", sw)
    for path in shell:
        check((DOCS / path).is_file() or path == "./", f"precached {path} exists")
    check("data/deals.json" in sw, "deals.json is handled (network-first)")

    print("index.html")
    html = (DOCS / "index.html").read_text(encoding="utf-8") if (DOCS / "index.html").is_file() else ""
    check('rel="manifest"' in html, "links the manifest")
    check("serviceWorker.register" in html, "registers the service worker")
    check("data/deals.json" in html, "loads data/deals.json")

    print("Deals data")
    data = load_json("data/deals.json") or {}
    check(data.get("schema") == 2, "schema version 2")
    stores = data.get("stores", [])
    deals = data.get("deals", [])
    check(bool(stores), f"{len(stores)} stores")
    check(all(STORE_FIELDS <= s.keys() for s in stores), "store entries complete")
    check(all(DEAL_FIELDS <= d.keys() for d in deals), f"{len(deals)} deals, all with required fields")
    check(len({d.get('id') for d in deals}) == len(deals), "deal ids are unique")
    ok_stores = [s["store"] for s in stores if s.get("status") == "ok"]
    print(f"    live: {', '.join(ok_stores) or 'none'} · generated {data.get('generated_at', '?')}")

    print()
    if problems:
        print(f"✗ {len(problems)} problem(s) found")
        return 1
    print("✓ PWA ready to deploy (GitHub Pages → branch, folder /docs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
