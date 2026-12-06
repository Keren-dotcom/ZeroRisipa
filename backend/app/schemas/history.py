from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.recipe import RecipeSummary


class FavoriteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    recipe: RecipeSummary
    favorited_at: datetime


class CookedRecipeCreate(BaseModel):
    recipe_id: int
    # Defaults to the recipe's own servings
    servings: int | None = Field(default=None, gt=0)


class CookedRecipeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recipe: RecipeSummary
    servings: int
    cooked_at: datetime
