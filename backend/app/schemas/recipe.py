from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.ingredient import IngredientRead
from app.schemas.pantry import PantryItemRead


class RecipeIngredientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ingredient: IngredientRead
    quantity: Decimal
    unit: str


class RecipeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    servings: int
    prep_time_minutes: int
    cook_time_minutes: int = 0
    # Computed from the ingredients: "vegetarian", "vegan", "fasting_fish", "lactose_free", "gluten_free"
    diet_tags: list[str] = []


class RecipeRead(RecipeSummary):
    instructions: str
    ingredients: list[RecipeIngredientRead]


class RecipePage(BaseModel):
    items: list[RecipeSummary]
    total: int
    limit: int
    offset: int


class MadeRequest(BaseModel):
    # Defaults to the recipe's own servings; ingredient quantities are scaled by servings / recipe.servings
    servings: int | None = Field(default=None, gt=0, le=100)


class MadeDeducted(BaseModel):
    ingredient_id: int
    ingredient: str
    quantity: Decimal
    unit: str


class MadeSkipped(BaseModel):
    ingredient_id: int
    ingredient: str
    reason: Literal["missing", "not_enough", "unit_mismatch", "expired"]
    short: Decimal  # how much is still missing, in `unit`
    unit: str


class MadeResult(BaseModel):
    dry_run: bool
    servings: int
    deducted: list[MadeDeducted]
    skipped: list[MadeSkipped]
    # The user's pantry after the deduction (unchanged on a dry run), same shape as GET /pantry
    pantry: list[PantryItemRead]
    # The new cooking history entry (null on a dry run)
    history_id: int | None = None
