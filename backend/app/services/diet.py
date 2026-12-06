"""Diet tags for recipes (ZER-16 / ZER-19).

A recipe's tags are computed from its ingredients, never typed by hand, so seed
recipes and AI-generated recipes are tagged the same way:

    ingredient.category  ->  diet group  ->  which diets allow it  ->  recipe tags

An ingredient whose category is missing or not in CATEGORY_TO_GROUP is "unknown".
A recipe with any unknown ingredient gets no diet tag at all, to be safe.
"""

from collections.abc import Iterable
from enum import Enum

from sqlalchemy import ColumnElement, and_, exists, func, not_, or_, select

from app.models import Ingredient, Recipe, RecipeIngredient


class Diet(str, Enum):
    vegetarian = "vegetarian"
    vegan = "vegan"
    fasting = "fasting"  # Orthodox "de post": same rules as vegan
    fasting_fish = "fasting_fish"  # "dezlegare la pește": fasting, but fish is allowed


# Diet groups an ingredient can belong to
MEAT, FISH, DAIRY, EGGS, HONEY, PLANT = "meat", "fish", "dairy", "eggs", "honey", "plant"

# Ingredient category (lowercase) -> diet group. Categories not listed here are "unknown".
# Vague categories such as "bakery" (pastries may contain butter or eggs), "sauces" or
# "pantry" are left out on purpose.
CATEGORY_TO_GROUP: dict[str, str] = {
    "meat": MEAT,
    "poultry": MEAT,
    "cold cuts": MEAT,
    "fish": FISH,
    "seafood": FISH,
    "dairy": DAIRY,
    "cheese": DAIRY,
    "eggs": EGGS,
    "honey": HONEY,
    "vegetables": PLANT,
    "fruit": PLANT,
    "grains": PLANT,
    "legumes": PLANT,
    "nuts": PLANT,
    "seeds": PLANT,
    "spices": PLANT,
    "herbs": PLANT,
    "oils": PLANT,
    "condiments": PLANT,
    "sweeteners": PLANT,
}

# Diet -> the groups it allows. An unknown ingredient is never allowed.
ALLOWED_GROUPS: dict[Diet, frozenset[str]] = {
    Diet.vegetarian: frozenset({PLANT, DAIRY, EGGS, HONEY}),
    Diet.vegan: frozenset({PLANT}),
    Diet.fasting: frozenset({PLANT}),
    Diet.fasting_fish: frozenset({PLANT, FISH}),
}

# Plain-language rules, used in the Gemini prompt
DIET_RULES: dict[Diet, str] = {
    Diet.vegetarian: "vegetarian: no meat, no fish or seafood",
    Diet.vegan: "vegan: no meat, fish, seafood, dairy, eggs or honey",
    Diet.fasting: "fasting (Orthodox): no meat, fish, seafood, dairy, eggs or honey",
    Diet.fasting_fish: "fasting with fish allowed: no meat, dairy, eggs or honey; fish and seafood are allowed",
}


def diet_group(category: str | None) -> str | None:
    """The diet group of an ingredient category, or None if unknown."""
    if not category:
        return None
    return CATEGORY_TO_GROUP.get(category.strip().lower())


def allowed_categories(diet: Diet) -> list[str]:
    return sorted(c for c, g in CATEGORY_TO_GROUP.items() if g in ALLOWED_GROUPS[diet])


def ingredient_allowed(category: str | None, diets: Iterable[Diet]) -> bool:
    """True if every selected diet allows an ingredient of this category."""
    group = diet_group(category)
    return all(group is not None and group in ALLOWED_GROUPS[d] for d in diets)


def tags_for_categories(categories: Iterable[str | None]) -> list[str]:
    """Diet tags of a recipe whose ingredients have these categories (in Diet order)."""
    groups = [diet_group(c) for c in categories]
    if not groups or None in groups:
        return []
    return [d.value for d in Diet if all(g in ALLOWED_GROUPS[d] for g in groups)]


def recipe_diet_tags(recipe: Recipe) -> list[str]:
    return tags_for_categories(link.ingredient.category for link in recipe.ingredients)


def matches_diets(diets: Iterable[Diet]) -> ColumnElement[bool]:
    """SQL condition: the recipe fits ALL the given diets.

    A recipe fits a diet if it has at least one ingredient and none of its ingredients
    has a category outside the diet's allowed categories (missing category = not allowed).
    """
    conditions: list[ColumnElement[bool]] = []
    for diet in set(diets):
        not_allowed = (
            select(RecipeIngredient.recipe_id)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(
                RecipeIngredient.recipe_id == Recipe.id,
                or_(
                    Ingredient.category.is_(None),
                    func.lower(func.trim(Ingredient.category)).not_in(allowed_categories(diet)),
                ),
            )
        )
        conditions.append(not_(exists(not_allowed)))
    if not conditions:
        return and_(True)
    has_ingredients = exists(
        select(RecipeIngredient.recipe_id).where(RecipeIngredient.recipe_id == Recipe.id)
    )
    return and_(has_ingredients, *conditions)
