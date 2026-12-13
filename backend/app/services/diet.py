"""Diet tags for recipes (ZER-16 / ZER-19).

A recipe's tags are computed from its ingredients, never typed by hand, so seed
recipes and AI-generated recipes are tagged the same way:

    ingredient.category  ->  which diets allow it  ->  recipe tags

An ingredient whose category is missing or not in CATEGORY_TO_GROUP is "unknown".
A recipe with any unknown ingredient gets no diet tag at all, to be safe.
"""

from collections.abc import Iterable
from enum import Enum

from sqlalchemy import ColumnElement, and_, exists, func, not_, or_, select

from app.models import Ingredient, Recipe, RecipeIngredient


class Diet(str, Enum):
    vegetarian = "vegetarian"
    vegan = "vegan"  # also what Orthodox fasting ("de post") allows, so there is no separate filter
    fasting_fish = "fasting_fish"  # "dezlegare la pește": plants plus fish; must contain fish
    lactose_free = "lactose_free"  # no dairy at all
    gluten_free = "gluten_free"


# Diet groups an ingredient can belong to
MEAT, FISH, DAIRY, EGGS, HONEY, PLANT = "meat", "fish", "dairy", "eggs", "honey", "plant"

# Ingredient category (lowercase) -> diet group. Categories not listed here are "unknown".
# Vague categories such as "bakery" (pastries may contain butter or eggs), "sauces" or
# "pantry" are left out on purpose.
# "grains" means wheat, rye, barley, oats and what is made from them (flour, bread, pasta);
# rice, corn, buckwheat etc. are "gluten-free grains". An unsure grain stays "grains" (safe side).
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
    "gluten-free grains": PLANT,
    "legumes": PLANT,
    "nuts": PLANT,
    "seeds": PLANT,
    "spices": PLANT,
    "herbs": PLANT,
    "oils": PLANT,
    "condiments": PLANT,
    "sweeteners": PLANT,
}

ALL_GROUPS = frozenset({MEAT, FISH, DAIRY, EGGS, HONEY, PLANT})

# Diet -> the groups it allows. An unknown ingredient is never allowed.
ALLOWED_GROUPS: dict[Diet, frozenset[str]] = {
    Diet.vegetarian: frozenset({PLANT, DAIRY, EGGS, HONEY}),
    Diet.vegan: frozenset({PLANT}),
    Diet.fasting_fish: frozenset({PLANT, FISH}),
    Diet.lactose_free: ALL_GROUPS - {DAIRY},
    Diet.gluten_free: ALL_GROUPS,
}

# Categories a diet forbids on top of its groups. Gluten-free: gluten grains, and
# condiments (soy sauce, some mustards and stock cubes contain wheat).
EXCLUDED_CATEGORIES: dict[Diet, frozenset[str]] = {
    Diet.gluten_free: frozenset({"grains", "condiments"}),
}

# Diet -> groups of which the recipe needs at least one ingredient. "Fasting with fish"
# is for fish days, so a recipe without fish is only vegan, not fasting_fish.
REQUIRED_GROUPS: dict[Diet, frozenset[str]] = {
    Diet.fasting_fish: frozenset({FISH}),
}

# Diet -> the ingredient categories it allows
ALLOWED_CATEGORIES: dict[Diet, frozenset[str]] = {
    diet: frozenset(
        c
        for c, g in CATEGORY_TO_GROUP.items()
        if g in groups and c not in EXCLUDED_CATEGORIES.get(diet, frozenset())
    )
    for diet, groups in ALLOWED_GROUPS.items()
}

# Diet -> the ingredient categories of which the recipe needs at least one
REQUIRED_CATEGORIES: dict[Diet, frozenset[str]] = {
    diet: frozenset(c for c, g in CATEGORY_TO_GROUP.items() if g in groups)
    for diet, groups in REQUIRED_GROUPS.items()
}

# Plain-language rules, used in the Gemini prompt
DIET_RULES: dict[Diet, str] = {
    Diet.vegetarian: "vegetarian: no meat, no fish or seafood",
    Diet.vegan: "vegan: no meat, fish, seafood, dairy, eggs or honey",
    Diet.fasting_fish: "fasting with fish: no meat, dairy, eggs or honey; every recipe must contain fish or seafood",
    Diet.lactose_free: "lactose-free: no dairy at all (milk, butter, cheese, cream, yogurt)",
    Diet.gluten_free: (
        "gluten-free: no wheat, rye, barley or oats, nothing made from them (flour, bread, pasta, "
        "breadcrumbs), and no sauces or condiments that may contain gluten (e.g. soy sauce)"
    ),
}


def diet_group(category: str | None) -> str | None:
    """The diet group of an ingredient category, or None if unknown."""
    if not category:
        return None
    return CATEGORY_TO_GROUP.get(category.strip().lower())


def _clean(category: str | None) -> str:
    return (category or "").strip().lower()


def allowed_categories(diet: Diet) -> list[str]:
    return sorted(ALLOWED_CATEGORIES[diet])


def ingredient_allowed(category: str | None, diets: Iterable[Diet]) -> bool:
    """True if every selected diet allows an ingredient of this category (unknown = not allowed)."""
    return all(_clean(category) in ALLOWED_CATEGORIES[d] for d in diets)


def tags_for_categories(categories: Iterable[str | None]) -> list[str]:
    """Diet tags of a recipe whose ingredients have these categories (in Diet order)."""
    cleaned = [_clean(c) for c in categories]
    if not cleaned or any(diet_group(c) is None for c in cleaned):
        return []
    return [
        d.value
        for d in Diet
        if all(c in ALLOWED_CATEGORIES[d] for c in cleaned)
        and (d not in REQUIRED_CATEGORIES or any(c in REQUIRED_CATEGORIES[d] for c in cleaned))
    ]


def recipe_diet_tags(recipe: Recipe) -> list[str]:
    return tags_for_categories(link.ingredient.category for link in recipe.ingredients)


def matches_diets(diets: Iterable[Diet]) -> ColumnElement[bool]:
    """SQL condition: the recipe fits ALL the given diets.

    A recipe fits a diet if it has at least one ingredient, none of its ingredients
    has a category outside the diet's allowed categories (missing category = not allowed)
    and, for diets in REQUIRED_CATEGORIES (fasting_fish), one ingredient is in them.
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
        if diet in REQUIRED_CATEGORIES:
            required = (
                select(RecipeIngredient.recipe_id)
                .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
                .where(
                    RecipeIngredient.recipe_id == Recipe.id,
                    func.lower(func.trim(Ingredient.category)).in_(sorted(REQUIRED_CATEGORIES[diet])),
                )
            )
            conditions.append(exists(required))
    if not conditions:
        return and_(True)
    has_ingredients = exists(
        select(RecipeIngredient.recipe_id).where(RecipeIngredient.recipe_id == Recipe.id)
    )
    return and_(has_ingredients, *conditions)
