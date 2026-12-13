"""Unit conversions for comparing recipe quantities with pantry quantities.

Every unit is reduced to a base unit: "g" for weight, "ml" for volume. Kitchen spoons and
cups are volumes (1 tsp = 5 ml, 1 tbsp = 15 ml, 1 cup = 240 ml). Grams and millilitres are
converted with the ingredient's density (salt ~1.2 g/ml, flour ~0.53 g/ml...); ingredients
not in the table are treated like water (1 g/ml), which is close enough for cooking.
Counted units (pcs, clove, slice...) have no base and only match themselves.

The frontend has the same table in frontend/src/utils/units.js; keep them in sync.
"""

import re
from decimal import Decimal

# unit -> (base unit, how many base units one unit is)
_UNITS: dict[str, tuple[str, Decimal]] = {
    "mg": ("g", Decimal("0.001")),
    "g": ("g", Decimal(1)),
    "kg": ("g", Decimal(1000)),
    "ml": ("ml", Decimal(1)),
    "cl": ("ml", Decimal(10)),
    "dl": ("ml", Decimal(100)),
    "l": ("ml", Decimal(1000)),
    "pinch": ("ml", Decimal("0.3")),
    "tsp": ("ml", Decimal(5)),
    "tbsp": ("ml", Decimal(15)),
    "cup": ("ml", Decimal(240)),
}

_ALIASES = {
    "gram": "g", "grams": "g", "kilogram": "kg", "kilograms": "kg",
    "litre": "l", "liter": "l", "litres": "l", "liters": "l",
    "teaspoon": "tsp", "teaspoons": "tsp", "tablespoon": "tbsp", "tablespoons": "tbsp",
    "cups": "cup", "pinches": "pinch",
}  # fmt: skip

# Grams per millilitre for common pantry staples. Matched on whole words of the
# ingredient name, longest key first ("olive oil" -> "oil", "brown sugar" -> "sugar").
DENSITY_G_PER_ML: dict[str, Decimal] = {
    "salt": Decimal("1.2"),
    "sugar": Decimal("0.85"),
    "powdered sugar": Decimal("0.56"),
    "flour": Decimal("0.53"),
    "oil": Decimal("0.92"),
    "butter": Decimal("0.96"),
    "honey": Decimal("1.42"),
    "rice": Decimal("0.85"),
    "rolled oats": Decimal("0.41"),
    "oats": Decimal("0.41"),
    "milk": Decimal("1.03"),
    "yogurt": Decimal("1.03"),
    "sour cream": Decimal("1.0"),
    "cream": Decimal("1.0"),
    "water": Decimal("1.0"),
    "vinegar": Decimal("1.01"),
    "soy sauce": Decimal("1.15"),
    "tomato paste": Decimal("1.1"),
    "pepper": Decimal("0.5"),
    "paprika": Decimal("0.46"),
    "cinnamon": Decimal("0.56"),
    "cocoa": Decimal("0.5"),
    "baking powder": Decimal("0.9"),
    "baking soda": Decimal("0.9"),
    "yeast": Decimal("0.6"),
}
DEFAULT_DENSITY = Decimal(1)


def normalize_unit(unit: str) -> str:
    unit = unit.strip().lower().rstrip(".")
    return _ALIASES.get(unit, unit)


def unit_factor(unit: str) -> tuple[Decimal, str]:
    """How many base units one `unit` is, and the base: "kg" -> (1000, "g"); "pcs" -> (1, "pcs")."""
    unit = normalize_unit(unit)
    base, factor = _UNITS.get(unit, (unit, Decimal(1)))
    return factor, base


def to_base(quantity: Decimal, unit: str) -> tuple[Decimal, str]:
    """300 g -> (300, "g"); 1.5 kg -> (1500, "g"); 1 tbsp -> (15, "ml"); 2 pcs -> (2, "pcs")."""
    factor, base = unit_factor(unit)
    return quantity * factor, base


def density(ingredient_name: str) -> Decimal:
    words = re.findall(r"[a-z]+", ingredient_name.lower())
    text = f" {' '.join(words)} "
    for key in sorted(DENSITY_G_PER_ML, key=len, reverse=True):
        if f" {key} " in text:
            return DENSITY_G_PER_ML[key]
    return DEFAULT_DENSITY


def conversion_factor(from_base: str, to_base_unit: str, ingredient_name: str) -> Decimal | None:
    """How many `to_base_unit` one `from_base` is for this ingredient, or None if the two
    can't be compared (e.g. pcs and g). Both arguments are base units (from unit_factor)."""
    if from_base == to_base_unit:
        return Decimal(1)
    if (from_base, to_base_unit) == ("ml", "g"):
        return density(ingredient_name)
    if (from_base, to_base_unit) == ("g", "ml"):
        return 1 / density(ingredient_name)
    return None
