"""
Decide whether a supermarket offer is vegan / vegan-friendly.

Tiers
-----
vegan    Explicit "vegan" claim, an all-vegan brand, or an inherently plant-based
         product (tofu, oat drink, "100 % pflanzlich" ...).
veggie   Vegan-friendly but check the label: vegetarian meat alternatives,
         offers where only some varieties are vegan ("versch. Sorten, auch vegan"),
         and brands with mixed vegan/vegetarian ranges.
produce  Fresh fruit & vegetables (naturally vegan). Detected from the store
         category or the EU quality class marking ("Kl. I", "Klasse 1").

Only product name, brand and the short store description are matched. Store
category names are used for produce detection only, never as a vegan signal
(Kaufland's category "Obst, Gemüse, Pflanzen" would otherwise match "pflanz...").
Do not feed product-detail pages into the matcher: they contain recipe teasers
such as "Rezept Vegan ...".
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Optional

TIER_RANK = {"produce": 0, "veggie": 1, "vegan": 2}


@dataclass(frozen=True)
class Match:
    tier: str
    reason: str

    @property
    def tag(self) -> str:
        return f"{self.tier}:{self.reason}"


def normalize(text: Optional[str]) -> str:
    """Lower-case, unescape HTML, drop soft hyphens/markup, collapse whitespace.

    Umlauts are kept, 'ß' becomes 'ss' (casefold), so patterns use 'ss'.
    """
    if not text:
        return ""
    text = html.unescape(str(text))
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("­", "").replace(" ", " ").replace("®", " ").replace("™", " ")
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.casefold()
    return re.sub(r"\s+", " ", text).strip()


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern)


# Letters that may appear inside German words, for our own word boundaries
_W = "a-zäöüß"
_B = rf"(?<![{_W}])"  # start of word
_E = rf"(?![{_W}])"  # end of word

# ---------------------------------------------------------------- vegan claims
# "versch. Sorten, auch vegan" -> only some varieties are vegan
_PARTIAL_ALWAYS = _rx(
    r"(auch|teilweise|teils|tlw\.?|z\.\s?t\.)\s+(als\s+|in\s+)?vegan|vegane\s+(variante|sorte)"
)
# "Teewurst oder vegane Teewurst": partial only if the part before "oder" is not vegan too
_PARTIAL_CONJ = _rx(r"\s(oder|bzw\.?|sowie)\s+(als\s+|in\s+)?(\w+\s+)?vegan")
_PARTIAL_CONJ_AFTER = _rx(r"vegan\w*\s+(oder|bzw\.?)\s")


def _is_partial(text: str) -> bool:
    if _PARTIAL_ALWAYS.search(text):
        return True
    m = _PARTIAL_CONJ.search(text)
    if m and not _VEGAN_CLAIM.search(text[:m.start()]):
        return True
    m = _PARTIAL_CONJ_AFTER.search(text)
    if m and not _VEGAN_CLAIM.search(text[m.end():]):
        return True
    return False


_VEGAN_CLAIM = _rx(rf"{_B}vegan\w*")
_NOT_VEGAN = _rx(rf"nicht\s+vegan|kein\w*\s+vegan")

_PLANT_CLAIM = _rx(
    rf"(100\s?%|rein|komplett|zu 100\s?%)\s+pflanzlich"
    rf"|{_B}pflanzlich\w*\s+(alternative|drink|getränk|brotaufstrich|aufstrich|burger|hack|wurst|"
    rf"schnitzel|nuggets|käse|kaese|joghurt|skyr|cuisine|creme|sahne|butter|protein)"
    rf"|{_B}pflanzlich{_E}|{_B}pflanzliche[rsnm]?{_E}"
    rf"|plant[\s\-]?based|auf pflanzenbasis|pflanzenbasiert"
)

# Inherently plant-based products (vegan unless an animal term survives neutralising)
_PLANT_PRODUCTS: list[tuple[str, re.Pattern]] = [
    ("pflanzendrink", _rx(
        rf"{_B}(hafer|soja|mandel|reis|erbsen|cashew|haselnuss|dinkel|kokos|kokosnuss|lupinen|pflanzen|oat)"
        rf"[\s\-]?(drink|getränk|milch|milk){_E}"
        rf"|{_B}(hafer|soja|mandel|kokos)[\s\-]?barista")),
    ("milchalternative", _rx(
        rf"{_B}(soja|hafer|lupinen|erbsen|cashew)[\s\-]?"
        rf"(joghurt|jogurt|gurt|dessert|pudding|cuisine|sahne|skyr|quark|frischkäse|käse|kaese|creme)")),
    ("alternative", _rx(
        rf"(fleisch|wurst|käse|kaese|milch|joghurt|jogurt|sahne|ei|eier|fisch|thunfisch|lachs|schinken|"
        rf"hack|burger|butter|mozzarella|feta|skyr|quark|frischkäse|aufschnitt)"
        rf"[\s\-]?(alternative|ersatz){_E}")),
    ("tofu", _rx(rf"tofu{_E}|{_B}tofu")),
    ("tempeh", _rx(r"tempeh")),
    ("seitan", _rx(rf"{_B}seitan")),
    ("jackfruit", _rx(r"jackfru(cht|it)")),
    ("sojaprodukt", _rx(
        rf"{_B}soja[\s\-]?(granulat|schnetzel|hack|medaillons?|geschnetzeltes|bolognese|steaks?|würfel)")),
    ("lupine", _rx(rf"{_B}lupinen[\s\-]?(schnitzel|hack|burger|wurst|steak|filet|aufstrich)")),
    ("texturiert", _rx(r"textur(iert|at)\w*\s+(soja|erbsen|weizen)")),
    ("falafel", _rx(rf"{_B}falafel")),
    ("hummus", _rx(rf"{_B}hum+[ou]s{_E}")),
]

# Brands that only sell vegan food
_VEGAN_BRANDS = [
    "vemondo", "alpro", "oatly", "violife", "simply v", "vly", "bedda", "taifun", "provamel",
    "planted", "like meat", "likemeat", "beyond meat", "billie green", "greenforce", "valsoia",
    "heura", "wheaty", "veganz", "wilmersburger", "mondarella", "food for future", "vehappy",
    "rewe bio \\+ vegan", "bio \\+ vegan", "nomoo", "minor figures", "naturli", "happy cheeze",
    "lord of tofu",
]
# Brands with mixed vegan / vegetarian ranges -> vegan-friendly, check label
_VEGGIE_BRANDS = [
    "garden gourmet", "mein veggie tag", "k-take it veggie", "take it veggie", "quorn",
    "the vegetarian butcher", "my vay", "endori", "katjes", "tartex",
]


def _brand_rx(names: Iterable[str]) -> re.Pattern:
    alts = "|".join(n.replace(" ", r"[\s\-]?") for n in names)
    return _rx(rf"{_B}({alts}){_E}")


_VEGAN_BRAND_RX = _brand_rx(_VEGAN_BRANDS)
_VEGGIE_BRAND_RX = _brand_rx(_VEGGIE_BRANDS)

_MEAT_NOUNS = (
    r"(würstchen|wurst|schnitzel|burger|nuggets?|frikadellen?|buletten?|hack|geschnetzeltes|aufschnitt|"
    r"salami|schinken|steaks?|bällchen|bolognese|filets?|spiess|döner|gyros|chicken|pastete|mett|"
    r"stäbchen|bratlinge?|cevapcici|gulasch|braten|frikadelle)"
)
_VEGGIE_RX = _rx(
    rf"{_B}(veggie|veggi|vegi){_E}|{_B}veggie[\s\-]?\w+"
    rf"|fleischlos|fleischfrei|ohne fleisch"
    rf"|vegetarisch\w*.{{0,25}}?{_MEAT_NOUNS}|{_MEAT_NOUNS}.{{0,25}}?vegetarisch"
)

# ------------------------------------------------------------- animal terms
# Phrases removed before the veto check because they *contain* an animal word
# but describe a plant product ("Hafermilch", "Käsealternative", "Erdnussbutter").
_VEG_WORD = r"(veggie|vegan\w*|vegetarisch\w*|pflanzlich\w*|fleischlos\w*|soja|tofu|seitan)"
_NEUTRALISE = _rx(
    rf"{_B}(hafer|soja|mandel|reis|erbsen|cashew|haselnuss|dinkel|kokos|kokosnuss|lupinen|pflanzen|nuss|oat)"
    rf"[\s\-]?(milch|milk|drink|joghurt|jogurt|sahne|butter|käse|kaese|quark|cuisine|creme|skyr|fraiche)"
    rf"|[{_W}\-]*(alternative|ersatz){_E}"
    rf"|(erdnuss|kakao|shea|nuss|mandel|cashew|kokos)[\s\-]?butter"
    rf"|ohne\s+(milch|ei|eier|fleisch|honig|gelatine)\w*|(milch|ei|laktose|gluten|fleisch)frei\w*"
    rf"|kokosnuss|kokosmilch|scheuermilch|sonnenmilch|reinigungsmilch|körpermilch"
    rf"|fleischtomate\w*|honigmelone\w*|butternut\w*|fleischlos\w*"
    # "Veggie-Bratwurst", "vegane Salami", "Bratwurst vegetarisch"
    rf"|{_B}{_VEG_WORD}[\s\-]+([{_W}]+[\s\-]+){{0,2}}?[{_W}]*?"
    rf"({_MEAT_NOUNS}|käse|kaese|schnitte|lachs|thunfisch|fisch|garnelen)[{_W}]*"
    rf"|{_B}[{_W}]*{_MEAT_NOUNS}[{_W}]*[\s,\-]+{_VEG_WORD}"
)
_ANIMAL = _rx(
    rf"{_B}("
    rf"\w*fleisch\w*|\w*wurst\w*|würstchen|\w*schinken\w*|salami|speck|bacon|mett|pastete|"
    rf"\w*hähnchen\w*|huhn|hühner\w*|pute[n]?\w*|truthahn|rind\w*|kalb\w*|schwein\w*|lamm\w*|"
    rf"hirsch\w*|reh|rehe|wild|wildschwein\w*|ente|enten\w*|gans|gänse\w*|kaninchen\w*|gyros|döner|"
    rf"\w*fisch\w*|\w*lachs\w*|thunfisch\w*|garnele\w*|shrimps?|hering\w*|forelle\w*|kabeljau|"
    rf"heilbutt|makrele\w*|sardine\w*|muschel\w*|calamar\w*|tintenfisch|krabben|scampi|tilapia|"
    rf"\w*käse\w*|\w*kaese\w*|\w*milch\w*|\w*joghurt\w*|\w*jogurt\w*|\w*quark\w*|\w*sahne\w*|schmand|"
    rf"rahm\w*|\w*butter\w*|molke\w*|kefir|skyr|mozzarella|mascarpone|feta|gouda|parmesan|"
    rf"parmigiano|cheddar|emmentaler|camembert|ricotta|crème fra[iî]che|creme fraiche|"
    rf"ei|eier\w*|eigelb|\w*honig\w*|gelatine|"
    rf"leerdammer|géramont|geramont|bresso|almighurt|milka|nutella"
    rf"){_E}"
    rf"|\w+(filets?|braten|steaks?|keulen?|brust){_E}"
)
_MEAT_FISH = _rx(
    rf"{_B}(\w*fleisch\w*|\w*wurst\w*|würstchen|\w*schinken\w*|salami|speck|bacon|\w*hähnchen\w*|huhn|"
    rf"pute[n]?\w*|rind\w*|kalb\w*|schwein\w*|lamm\w*|hirsch\w*|wild|ente|enten\w*|gans|gänse\w*|"
    rf"\w*fisch\w*|\w*lachs\w*|thunfisch\w*|garnele\w*|shrimps?|hering\w*|gelatine){_E}"
    rf"|\w+(braten|keulen?|brust){_E}"
)

# ------------------------------------------------------------ non-food / produce
_NON_FOOD = _rx(
    r"entkalk|reinig|spülmittel|spülmaschin|waschmittel|weichspül|shampoo|duschgel|seife|zahnpasta|"
    r"\bdeo\b|kosmetik|gesichtspflege|körperpflege|bodylotion|creme für|tierfutter|katzen|hunde|"
    r"dünger|blumenerde|kerze|teelicht|topf ø|kulturtopf|übertopf|orchidee|amaryllis|kalanchoe|"
    r"weihnachtsstern|blumenstrauss|strauss|zimmerpflanze|grünpflanze|bromelie|hyazinthe|"
    r"phalaenopsis|tannenbaum|nordmanntanne|nahrungsergänzung|medizinprodukt|tabletten|kapseln|"
    r"\berde\b|presse\b|pfanne|\bwok\b|topfset|schneidebrett"
)
_PRODUCE_CLASS = _rx(r"\b(kl\.|klasse|handelsklasse)\s?(i|1)\b")
_PRODUCE_CATEGORY = _rx(r"obst|gemüse|gemuese")
_PRODUCE_WORDS = _rx(
    rf"{_B}(äpfel|apfel|tafeläpfel|birnen?|bananen?|orangen?|clementinen?|mandarinen?|zitronen?|limetten?|"
    rf"grapefruits?|pomelo|kiwis?|ananas|mangos?|avocados?|trauben|tafeltrauben|erdbeeren|himbeeren|"
    rf"heidelbeeren|kulturheidelbeeren|johannisbeeren|litschi|datteln|feigen|granatäpfel|melonen?|"
    rf"kartoffeln|speisekartoffeln|süsskartoffeln|möhren|speisemöhren|karotten|zwiebeln|knoblauch|"
    rf"tomaten|rispentomaten|cherrytomaten|romatomaten|gurken?|paprika|spitzpaprika|zucchini|auberginen?|"
    rf"brokkoli|broccoli|blumenkohl|kohlrabi|spitzkohl|rotkohl|weisskohl|wirsing|rosenkohl|grünkohl|"
    rf"sellerie|lauch|porree|spinat|babyspinat|salat|kopfsalat|eisbergsalat|rucola|feldsalat|chicorée|"
    rf"champignons|pilze|ingwer|kürbis|rote bete|radieschen|fenchel|spargel|bohnen|prinzessbohnen|"
    rf"kräuter|petersilie|basilikum|schnittlauch|walnüsse|haselnüsse|erdnüsse|mandeln)"
)


def _strip_neutral(text: str) -> str:
    return _NEUTRALISE.sub(" ", text)


def classify(
    name: str,
    brand: Optional[str] = None,
    description: Optional[str] = None,
    category: Optional[str] = None,
) -> Optional[Match]:
    """Return the vegan Match for an offer, or None if it is not vegan-friendly."""
    text = normalize(" ".join(p for p in (brand, name, description) if p))
    if not text:
        return None
    cat = normalize(category)
    residual = _strip_neutral(text)
    has_animal = bool(_ANIMAL.search(residual))
    non_food = bool(_NON_FOOD.search(text)) or bool(_NON_FOOD.search(cat))

    if _NOT_VEGAN.search(text):
        return None

    # 1. All-vegan brands: trust the brand.
    m = _VEGAN_BRAND_RX.search(text)
    if m:
        return Match("vegan", f"brand:{m.group(1)}")

    # 2. Explicit vegan claim.
    if _VEGAN_CLAIM.search(text):
        # "Vegane Bratwurst oder Rostbratwurst": an animal product survives neutralising
        if _is_partial(text) or (has_animal and _MEAT_FISH.search(residual)):
            return Match("veggie", "some varieties vegan")
        return Match("vegan", "labelled vegan")

    # 3. Inherently plant-based products and plant-based wording.
    if not has_animal and not non_food:
        for label, rx in _PLANT_PRODUCTS:
            if rx.search(text):
                return Match("vegan", label)
        if _PLANT_CLAIM.search(text):
            return Match("vegan", "pflanzlich")

    # 4. Vegetarian alternatives and mixed vegan/vegetarian brands.
    if not _MEAT_FISH.search(residual):
        m = _VEGGIE_BRAND_RX.search(text)
        if m and not non_food:
            return Match("veggie", f"brand:{m.group(1)}")
        m = _VEGGIE_RX.search(text)
        if m and not non_food:
            return Match("veggie", "vegetarian alternative")

    # 5. Fresh produce.
    if not has_animal and not non_food:
        if _PRODUCE_CLASS.search(text) or (
            _PRODUCE_CATEGORY.search(cat) and _PRODUCE_WORDS.search(text)
        ):
            return Match("produce", "fruit & veg")
    return None


def tag_item(item) -> bool:
    """Classify a DiscountItem in place. Returns True if it is vegan-friendly."""
    res = classify(
        getattr(item, "product_name", ""),
        getattr(item, "brand", None),
        getattr(item, "description", None),
        getattr(item, "category", None),
    )
    if res is None:
        return False
    item.tier = res.tier
    item.matched_vegan_tag = res.tag
    return True


def filter_vegan(items: Iterable, tiers: Iterable[str] = ("vegan", "veggie", "produce")) -> list:
    """Tag items and keep those whose tier is in `tiers`."""
    wanted = set(tiers)
    return [it for it in items if tag_item(it) and it.tier in wanted]
