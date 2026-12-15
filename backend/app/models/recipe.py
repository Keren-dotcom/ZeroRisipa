from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.ingredient import Ingredient


class Recipe(TimestampMixin, Base):
    """Predefined recipe from the internal database."""

    __tablename__ = "recipes"
    __table_args__ = (
        CheckConstraint("servings > 0", name="servings_positive"),
        CheckConstraint("prep_time_minutes >= 0", name="prep_time_non_negative"),
        CheckConstraint("cook_time_minutes >= 0", name="cook_time_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text)
    servings: Mapped[int] = mapped_column(Integer)
    prep_time_minutes: Mapped[int] = mapped_column(Integer)
    cook_time_minutes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # "en" or "ro": the language of the name, description and steps (ingredient names stay as in the catalogue)
    language: Mapped[str] = mapped_column(String(2), default="en", server_default="en", index=True)

    ingredients: Mapped[list["RecipeIngredient"]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan"
    )

    @property
    def diet_tags(self) -> list[str]:
        """vegetarian / vegan / fasting_fish / lactose_free / gluten_free, computed from the ingredients' categories."""
        from app.services.diet import recipe_diet_tags  # local import: services import the models

        return recipe_diet_tags(self)


class RecipeIngredient(Base):
    """Recipe–ingredient link, with the required quantity."""

    __tablename__ = "recipe_ingredients"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    recipe_id: Mapped[int] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    ingredient_id: Mapped[int] = mapped_column(
        ForeignKey("ingredients.id", ondelete="RESTRICT"), primary_key=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    unit: Mapped[str] = mapped_column(String(20))

    recipe: Mapped["Recipe"] = relationship(back_populates="ingredients")
    ingredient: Mapped["Ingredient"] = relationship(back_populates="recipe_links")


class RecipePin(Base):
    """A recipe pinned by a user. Pins never expire; they stay until the user unpins."""

    __tablename__ = "recipe_pins"

    # NOTE: "users.id" assumes your users table is called "users"
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    recipe_id: Mapped[int] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    pinned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RecipeSuggestion(Base):
    """A recipe shown to a user after pressing "Generate recipes".
    It is visible for RECIPE_TTL (see the recipes routes) and then disappears, unless it is pinned."""

    __tablename__ = "recipe_suggestions"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    recipe_id: Mapped[int] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

class RecipeFavorite(Base):
    """A recipe the user marked as favorite (heart). Unlike pins, favorites have their own page."""

    __tablename__ = "recipe_favorites"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    recipe_id: Mapped[int] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    favorited_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    recipe: Mapped["Recipe"] = relationship()


class CookedRecipe(Base):
    """One entry in a user's cooking history: the user cooked this recipe at `cooked_at`.
    The same recipe can appear many times. ZER-17's "Made" endpoint will also write here."""

    __tablename__ = "cooked_recipes"
    __table_args__ = (CheckConstraint("servings > 0", name="servings_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id", ondelete="CASCADE"))
    servings: Mapped[int] = mapped_column(Integer)
    cooked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    recipe: Mapped["Recipe"] = relationship()
