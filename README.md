# 🌱 Vegan Deals

A small Progressive Web App that collects this week's supermarket offers from
**Lidl, Aldi Nord, REWE, Kaufland, Penny, Netto, EDEKA, Bio Company and Budni**, keeps the vegan and
vegan-friendly ones and shows them as a clean, searchable summary – installable
on your phone and usable offline.

```
main.py ──► scrapers/*  ──► vegan_matcher.py ──► docs/data/deals.json ──► docs/ (PWA)
            (one per store)  (vegan / veggie /       (+ output/*.json|csv)    on GitHub Pages
                              fruit & veg)
```

A GitHub Action runs the scraper every Monday and Thursday morning and commits
the new `deals.json`; GitHub Pages serves the app from `docs/`.

## Quick start

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt

python main.py                    # default postcode 12487 (Berlin)
python main.py 80331              # another postcode (REWE & Kaufland pick the nearest market)
python main.py --stores rewe penny  # refresh only some stores, keep the rest
python -m pytest -q               # matcher tests
python verify_pwa.py              # sanity-check docs/ before deploying

python -m http.server 8000 -d docs   # then open http://localhost:8000
```

The run prints a per-store summary and writes `docs/data/deals.json` plus a
dated JSON/CSV archive in `output/` (skip with `--no-archive`). It exits with
code 1 only if *no* store could be read.

## The app

- Headline with the number of vegan deals this week, the validity window and which stores are live.
- Store cards (tap to filter) show vegan deals per store and how many offers were checked.
- "Biggest savings" strip, full-text search, sorting (by store, discount, price, name).
- Category chips: **Vegan**, **Vegan-friendly**, **Fruit & veg** (off by default).
- Each deal: price, crossed-out price and discount, loyalty/app price (REWE Bonus, Penny App, Kaufland Card),
  pack size and unit price, validity, why it was classified, and a link to the store page.
- ☆ shopping list with running total (stored on the device), dark mode, offline mode, install button.

## Stores

| Store | Source | Notes |
|---|---|---|
| Aldi Nord | `__NEXT_DATA__` of aldi-nord.de/angebote | National offers |
| REWE | Offer page of the nearest market + offer tiles API | Regional, nearest market to the postcode. REWE refuses GitHub's servers (HTTP 403) but works from a home connection – see *REWE from your PC* below. |
| Kaufland | Offer page rendered for the nearest store | Regional, nearest store to the postcode |
| Penny | JSON-LD on penny.de/angebote, detail pages for discount/app price | National offers |
| Lidl | Lidl online-shop search (vegan, pflanzlich, tofu, …) | Lidl's weekly *food* leaflet is images only, so only discounted items found via the shop search appear. Lidl rate-limits this API (HTTP 401); the run backs off and keeps the last known Lidl deals. |
| Netto | netto-online.de | **Currently unavailable**: the site answers automated requests with HTTP 403. The app shows Netto as "Unavailable"; the scraper picks it up automatically if access is allowed again. |
| Bio Company | Offer cards on angebote.biocompany.de, incl. the store's own *Vegan* tag | Berlin/Hamburg/Potsdam/Dresden organic chain. Only the 48 biggest discounts are on the main page; the rest load via URLs the site's robots.txt excludes, so they are skipped. "Tagespreis" items have no price and are skipped. |
| Budni | The website's own offer API (`budni.de/api/...`): weekly, weekend and "happy" deals | Drugstore with food; ~10 stores in Berlin, most in Hamburg. Offers are the same in almost every store; the store with the closest postcode is used. |
| EDEKA | – | **Currently unavailable**: edeka.de answers automated requests with "Access Denied" (HTTP 403). The app links to edeka.de/angebote instead. |

When a store fails, deals from the previous run that are still valid are kept
and marked as "from the previous update".

**dm** is not included: dm has no weekly price offers (fixed "Dauerpreise"),
and the product API behind dm.de forbids automated access in its robots.txt.

## How products are classified (`vegan_matcher.py`)

1. **Not food** (descaler, plants, pans, …) → dropped.
2. **Vegan** – a known vegan brand (Vemondo, Alpro, Oatly, Violife, Like, Planted, …),
   an explicit "vegan" claim, or an inherently plant-based product
   (Haferdrink, Tofu, Tempeh, Hummus, "100 % pflanzlich", …) without animal ingredients.
3. **Vegan-friendly** – only some varieties are vegan ("auch vegan", "Teewurst oder vegane Teewurst")
   or a vegetarian product/brand (Garden Gourmet, Mein Veggie Tag, Katjes, …).
4. **Fruit & veg** – fresh produce (EU class "Kl. I", produce categories).

Plant phrases such as "Hafermilch", "vegane Salami" or "Käsealternative" are
neutralised before the animal-ingredient check, so they are not mistaken for
dairy or meat. Matching is automatic – always check the label.

To add a brand or keyword, edit the lists at the top of `vegan_matcher.py` and
add a case to `tests/test_vegan_matcher.py`.

## Deploy (GitHub Pages)

1. Push the repository to GitHub.
2. *Settings → Pages*: deploy from branch, folder **`/docs`**.
3. *Actions → Update vegan deals → Run workflow* for a first data refresh
   (needs *Settings → Actions → Workflow permissions: Read and write*).
4. Open `https://<user>.github.io/<repo>/` on your phone → *Install app* / *Add to Home Screen*.

All paths in the PWA are relative, so it works under any sub-path.

### REWE from your PC

REWE answers requests from GitHub's data-centre servers with HTTP 403, so the
workflow only carries the last known REWE deals forward. `local_update.py`
refreshes REWE from your own connection, plus any other store the latest GitHub
run could not update, and pushes the new `deals.json`:

```powershell
.venv\Scripts\python.exe local_update.py --dry-run   # test: refresh only, no commit
.venv\Scripts\python.exe local_update.py             # pull, refresh REWE, commit + push
```

Run it on Monday and Thursday after the workflow (06:30), e.g. with Windows Task Scheduler:

```powershell
$py = "$PWD\.venv\Scripts\python.exe"
$action  = New-ScheduledTaskAction -Execute $py -Argument "local_update.py" -WorkingDirectory $PWD
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Thursday -At 08:00
$set     = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
Register-ScheduledTask -TaskName "Vegan Deals - REWE" -Action $action -Trigger $trigger -Settings $set
```

`-StartWhenAvailable` runs a missed update as soon as the PC is on again.
The log is in `output/local_update.log`. Remove the task with
`Unregister-ScheduledTask -TaskName "Vegan Deals - REWE"`.

## Project layout

```
main.py               CLI & pipeline: scrape → classify → dedupe → deals.json
config.py             default postcode, timeouts, store list, output paths
models.py             DiscountItem / StoreResult (pydantic)
vegan_matcher.py      vegan / veggie / produce classification
scrapers/             base.py (HTTP, retries, helpers) + one module per store
tests/                matcher tests
docs/                 the PWA: index.html, sw.js, manifest.json, icons/, data/deals.json
verify_pwa.py         pre-deploy check
.github/workflows/    scheduled update
```

## deals.json (schema 2)

```jsonc
{
  "schema": 2, "generated_at": "…", "postal_code": "12487",
  "week": {"number": 51, "from": "2026-12-14", "to": "2026-12-19"},
  "summary": {"total": 95, "by_tier": {"produce": 86, "veggie": 2, "vegan": 7}},
  "stores": [{"store_id": "rewe", "store": "REWE", "status": "ok|empty|blocked|error",
              "message": null, "location": "…", "offers_scanned": 343, "deals_found": 21}],
  "deals": [{"id": "…", "store_id": "rewe", "store": "REWE", "name": "Haferdrink Barista",
             "brand": "Oatly", "price": 1.79, "original_price": 2.55, "discount_percent": 30,
             "loyalty_price": null, "loyalty_label": "+0,10 € REWE Bonus", "pack_size": "je 1-l-Pckg.",
             "unit_price": null, "valid_from": "2026-12-14", "valid_to": "2026-12-19",
             "url": "…", "image": "…", "tier": "vegan", "reason": "brand:oatly"}]
}
```

Prices are as published by the stores; regional prices may differ.
