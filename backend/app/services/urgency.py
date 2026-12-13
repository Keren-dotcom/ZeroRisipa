"""How urgently a recipe saves food from the user's pantry.

Gemini is asked to favour soon-to-expire ingredients, but the order of its answer is not
reliable, so the Recipes page sorts generated recipes by this score instead.
"""

from collections.abc import Iterable
from datetime import date

from app.models import PantryItem, Recipe


def ingredient_weight(days_left: int) -> float:
    """1.0 for an item expiring today, 0.5 tomorrow, 0.25 in 3 days... Expired items count 0
    (they should not be eaten, so a recipe gets no credit for using them)."""
    if days_left < 0:
        return 0.0
    return 1.0 / (1 + days_left)


def soonest_expiry_by_name(pantry_items: Iterable[PantryItem]) -> dict[str, date]:
    """Ingredient name (lower case) -> earliest expiry date among the user's pantry items.
    Matched by name because the pantry may hold the user's own copy of a shared ingredient."""
    soonest: dict[str, date] = {}
    for item in pantry_items:
        name = item.ingredient.name.strip().lower()
        if name not in soonest or item.expiry_date < soonest[name]:
            soonest[name] = item.expiry_date
    return soonest


def urgency_score(recipe: Recipe, soonest: dict[str, date], today: date | None = None) -> float:
    """Sum of ingredient_weight over the recipe's distinct ingredients that are in the pantry.
    Higher = uses more of the food that expires soonest."""
    today = today or date.today()
    names = {ri.ingredient.name.strip().lower() for ri in recipe.ingredients}
    return sum(ingredient_weight((soonest[name] - today).days) for name in names if name in soonest)
