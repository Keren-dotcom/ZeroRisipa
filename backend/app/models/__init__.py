# Import every model here so Alembic sees it during autogenerate.
from app.db.base import Base  # noqa: F401
from app.models.custom_filter import CustomFilter  # noqa: F401
from app.models.ingredient import Ingredient  # noqa: F401
from app.models.pantry_item import PantryItem  # noqa: F401
from app.models.recipe import (  # noqa: F401
    CookedRecipe,
    Recipe,
    RecipeFavorite,
    RecipeIngredient,
    RecipePin,
    RecipeSuggestion,
)
from app.models.user import User  # noqa: F401
