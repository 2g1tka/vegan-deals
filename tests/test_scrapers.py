"""Offline parser tests for scrapers, using trimmed copies of real store data."""

from datetime import date

from scrapers.biocompany import BioCompanyScraper
from scrapers.budni import BudniScraper
from vegan_matcher import classify

BUDNI_PRODUCT = {
    "articleId": 3949793000, "gtin": "4005514051759", "name": "Cremig Toskana", "brand": "TARTEX",
    "isOwnBrand": False, "priceInCents": 269,
    "discountInfo": {"discountPriceInCents": 199, "discountText": "-26%",
                     "manufacturerRecommendationRetailPriceInCents": 269, "referencePriceInCents": 0},
    "offers": [{"title": "BU Alle 51.26", "validFrom": "2026-12-14", "validTo": "2026-12-20",
                "type": "weekDeal", "discountText": "-26%", "discountPriceInCents": 199}],
    "unitInfo": {"amount": 0.14, "priceInCents": 1421, "measure": "KG"},
    "image": {"baseUri": "https://api-gateway-prod.budni-service.app/image/public/epim/abc/"},
    "topLevelCategory": "04",
}

BIO_COMPANY_HTML = """
<div class="offerCategoryNavValidity">gültig bis 06.01.</div>
<p>Angebote gültig vom 17.12. bis 06.01.2027</p>
<div class="mod modOfferCard"><div class="inner">
  <div class="offerCardMedia"><img class="offerCardImage" alt="" src="/media/6b/streusel.png">
    <span class="offerCardDiscount">-20<small>%</small></span></div>
  <div class="offerCardContent">
    <span class="offerCardManufacturer">Konditorei Tillmann</span>
    <span class="offerCardTitle">Streuselschnecke Apfel-Zimt</span>
    <div class="offerCardTags"><span class="offerCardTag">Vegan</span></div>
    <div class="offerCardFoot"><div class="offerCardAmount"><span class="offerCardUnit">1 stk</span></div>
      <div class="mod modOfferPrice"><div class="inner">
        <span class="offerPriceRegular">2,99 €</span><span class="offerPriceSale">2,<sup>39</sup></span>
      </div></div></div></div></div></div>
<div class="mod modOfferCard"><div class="inner"><div class="offerCardContent">
    <span class="offerCardTitle">Orangen</span>
    <div class="offerCardFoot"><span class="offerCardUnit">1 kg</span>
      <div class="mod modOfferPrice"><div class="inner"><span class="offerPriceNote">Tagespreis</span></div></div>
</div></div></div></div>
<div class="mod modOfferCard"><div class="inner"><div class="offerCardContent">
    <span class="offerCardManufacturer"></span>
    <span class="offerCardTitle">Datteln "Medjool"</span>
    <span class="offerCardVariantNote">"Königin" der Datteln</span>
    <div class="offerCardFoot"><span class="offerCardUnit">200 g Schachtel</span>
      <span class="offerCardBasePrice">1 kg = 16,65 €</span>
      <div class="mod modOfferPrice"><div class="inner">
        <span class="offerPriceRegular">3,99 €</span><span class="offerPriceSale">3,<sup>33</sup></span>
</div></div></div></div></div></div>
"""


def test_budni_product():
    item = BudniScraper("12487").map_product(BUDNI_PRODUCT)
    assert item.product_name == "Cremig Toskana"
    assert item.brand == "Tartex"
    assert item.price == 1.99 and item.original_price == 2.69 and item.discount_percent == 26
    assert item.pack_size == "140 g"
    assert item.unit_price == "1 kg = 14,21 €"
    assert (item.valid_from, item.valid_to) == ("2026-12-14", "2026-12-20")
    assert item.category == "Lebensmittel & Getränke"
    assert item.product_url == "https://www.budni.de/sortiment/produkte/3949793000"
    assert item.image_url.endswith("/abc/small.webp")
    # Tartex spreads: plant-based brand, but check the label -> vegan-friendly
    assert classify(item.product_name, item.brand, item.description, item.category).tier == "veggie"


def test_budni_product_without_price_is_skipped():
    assert BudniScraper("12487").map_product({**BUDNI_PRODUCT, "discountInfo": None, "offers": []}) is None


def test_budni_closest_market():
    markets = [
        {"id": 1, "contact": {"zip": "22045"}},
        {"id": 2, "contact": {"zip": "10245"}},
        {"id": 3, "contact": {"zip": "12161"}},
        {"id": 4, "contact": {"zip": "12489"}, "reopenDate": "2027-02-01"},  # closed
    ]
    assert BudniScraper.closest_market(markets, "12487")["id"] == 3
    assert BudniScraper.closest_market(markets, "20095")["id"] == 1
    assert BudniScraper.closest_market([], "12487") is None


def test_biocompany_cards():
    scraper = BioCompanyScraper("12487")
    items = scraper.parse_page(BIO_COMPANY_HTML, today=date(2026, 12, 17))
    assert scraper.offers_scanned == 3  # the "Tagespreis" card has no price and is skipped
    bun, dates = items
    assert bun.product_name == "Streuselschnecke Apfel-Zimt" and bun.brand == "Konditorei Tillmann"
    assert bun.price == 2.39 and bun.original_price == 2.99 and bun.discount_percent == 20
    assert (bun.valid_from, bun.valid_to) == ("2026-12-17", "2027-01-06")
    assert bun.image_url == "https://angebote.biocompany.de/media/6b/streusel.png"
    assert classify(bun.product_name, bun.brand, bun.description, bun.category).tier == "vegan"
    assert dates.category == "Obst & Gemüse" and dates.unit_price == "1 kg = 16,65 €"
    assert classify(dates.product_name, dates.brand, dates.description, dates.category).tier == "produce"


def test_biocompany_validity_without_years():
    v = BioCompanyScraper.validity
    assert v("gültig vom 29.12. bis 03.01.", date(2026, 12, 29)) == ("2026-12-29", "2027-01-03")
    assert v("gültig vom 29.12. bis 03.01.", date(2027, 1, 2)) == ("2026-12-29", "2027-01-03")
    assert v("gültig vom 17.12. bis 06.01.2027", date(2026, 12, 17)) == ("2026-12-17", "2027-01-06")
    assert v("gültig vom 08.12. bis 13.12.", date(2026, 12, 10)) == ("2026-12-08", "2026-12-13")
    assert v("keine Angabe", date(2026, 12, 17)) == (None, None)
