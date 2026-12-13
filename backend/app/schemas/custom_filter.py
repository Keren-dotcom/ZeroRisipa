from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator


Category = Annotated[str, Field(min_length=1, max_length=50)]
IngredientId = Annotated[int, Field(gt=0)]


class CustomFilterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    excluded_categories: list[Category] = Field(default_factory=list)
    excluded_ingredient_ids: list[IngredientId] = Field(default_factory=list)

    @field_validator("excluded_categories")
    @classmethod
    def normalize_categories(cls, values: list[str]) -> list[str]:
        categories = [value.strip().lower() for value in values]
        if any(not category for category in categories):
            raise ValueError("Categories cannot be blank")
        return list(dict.fromkeys(categories))

    @field_validator("excluded_ingredient_ids")
    @classmethod
    def unique_ingredient_ids(cls, values: list[int]) -> list[int]:
        return list(dict.fromkeys(values))


class CustomFilterUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    excluded_categories: list[Category] | None = None
    excluded_ingredient_ids: list[IngredientId] | None = None

    @field_validator("excluded_categories")
    @classmethod
    def normalize_categories(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        categories = [value.strip().lower() for value in values]
        if any(not category for category in categories):
            raise ValueError("Categories cannot be blank")
        return list(dict.fromkeys(categories))

    @field_validator("excluded_ingredient_ids")
    @classmethod
    def unique_ingredient_ids(cls, values: list[int] | None) -> list[int] | None:
        return list(dict.fromkeys(values)) if values is not None else None


class CustomFilterRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    name: str
    excluded_categories: list[str]
    excluded_ingredient_ids: list[int]
    created_at: datetime
    updated_at: datetime
