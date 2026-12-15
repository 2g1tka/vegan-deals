"""Tests for vegan_matcher.classify, using real offer texts from German stores."""

import pytest

from vegan_matcher import classify


def tier(name, brand=None, desc=None, category=None):
    m = classify(name, brand, desc, category)
    return m.tier if m else None


@pytest.mark.parametrize(
    "name, brand, desc",
    [
        ("Vegane Karamellkekse", "VEMONDO", "Mit Zartbitterschokolade. Je 200 g"),
        ("Oatly Haferdrink Barista", None, "versch. Sorten, je 1-l-Pckg."),
        ("Original", "RAMA", "100 % pflanzlich; zum Streichen, Backen und Kochen"),
        ("Räuchertofu", None, "je 200 g"),
        ("Tofu-Würstchen", None, None),
        ("Soja Joghurtalternative", "ALPRO", "Natur"),
        ("Käsealternative Scheiben", "SIMPLY V", None),
        ("Vegane Mühlen Salami", "RÜGENWALDER MÜHLE", None),
        ("Veganer Bacon", "BILLIE GREEN", None),
        ("Kokosmilch", None, "je 400-ml-Dose"),
        ("Hummus Classic", None, "je 175-g-Becher"),
        ("Blanc de Blancs trocken vegan, Schaumwein", "HENKELL", None),
        ("Haferdrink ungesüßt", "K-CLASSIC", None),
        ("Like Chicken", "LIKE MEAT", None),
        ("Rügenwalder Vegane Mühlen Salami oder Veganer Schinken Spicker Mortadella", None, None),
    ],
)
def test_vegan(name, brand, desc):
    assert tier(name, brand, desc) == "vegan"


@pytest.mark.parametrize(
    "name, brand, desc",
    [
        ("Kaubonbon-Streifen", "FRITT", "versch. Sorten, auch vegan"),
        ("Veggie Bratwurst", None, None),
        ("Vegetarische Schnitzel", "GARDEN GOURMET", None),
        ("Fruchtgummi", "KATJES", "versch. Sorten"),
        ("Bratwurst vegetarisch", None, None),
        ("Teewurst oder vegane Teewurst", "RÜGENWALDER MÜHLE", None),
        ("Vegane Bratwurst oder Rostbratwurst", None, None),
    ],
)
def test_vegan_friendly(name, brand, desc):
    assert tier(name, brand, desc) == "veggie"


@pytest.mark.parametrize(
    "name, desc, category",
    [
        ("Tafeläpfel", "»Nicoter«, süß-säuerlich, Kl. I", "Obst, Gemüse, Pflanzen"),
        ("Bananen", "Lose Ware; Klasse 1; Costa Rica", None),
        ("Speisekartoffeln", "Festkochend; Deutschland", "Obst & Gemüse"),
        ("Honigmelone", "Kl. I", None),
    ],
)
def test_produce(name, desc, category):
    assert tier(name, None, desc, category) == "produce"


@pytest.mark.parametrize(
    "name, brand, desc, category",
    [
        # "hafer" inside a meat product (oat-fattened goose)
        ("Ungar. Hafermastgans", None, "je kg", "Fleisch, Geflügel, Wurst"),
        # brand with a vegan range, but this is meat
        ("Teewurst", "RÜGENWALDER MÜHLE", "fein oder grob", None),
        # "pflanzlich" on a non-food item
        ("Entkalker »EcoDecalk«", "DE'LONGHI", "Aus Rohstoffen pflanzlichen Ursprungs", None),
        # category "Pflanzen" must not count as plant-based, and potted plants are not produce
        ("Amaryllis", None, "versch. Farben, Topf Ø 12 cm", "Obst, Gemüse, Pflanzen"),
        # dairy / meat / fish
        ("Feine Butter", "MEGGLE", "Besonders rahmig", None),
        ("Streichzart", "MEGGLE", "Aus Butter und Rapsöl; pflanzlich", None),
        ("Schottischer Räucherlachs", None, "geräuchert", None),
        ("Bockwürste XXL", "GUT DREI EICHEN", "Gebrüht; geräuchert", None),
        ("Frischkäsegipfel", None, "Frischkäsezubereitung", None),
        ("Hähnchenbrustfilet-Teilstücke XXL", None, "Frisch", None),
        ("Eiernudeln", None, None, None),
        ("Vollmilchschokolade", None, None, None),
        # ordinary items that used to match on brand / keywords
        ("Kaffee", "MELITTA", "je 500 g", None),
        ("Fertiggericht", "FROSTA", None, None),
        ("Rotwein trocken", None, None, None),
        # words containing "ei" are not eggs, but nothing vegan here either
        ("Reis Langkorn", None, None, None),
        ("Original", "RAMA", "Cremefine zum Kochen", None),
        # explicit negation
        ("Gummibärchen", None, "nicht vegan", None),
        # kitchenware from the Lidl search
        ("Tofupresse", None, None, "Kategorien/Haushalt & Küche"),
    ],
)
def test_not_vegan(name, brand, desc, category):
    assert tier(name, brand, desc, category) is None


def test_reason_mentions_brand():
    m = classify("Haferdrink Barista", "OATLY")
    assert m and m.reason == "brand:oatly"


def test_html_and_soft_hyphens_are_normalised():
    assert tier("Pflanzen­drink Hafer", None, "<b>vegan</b>") == "vegan"
