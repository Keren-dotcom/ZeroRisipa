"""Mark a recipe as made: subtract its ingredients from the user's pantry (ZER-17).

Rules:
* Pantry items that expire first are used first (FEFO: first expired, first out).
* Expired items (expiry_date before today) are never used; if they are all the user has,
  the ingredient is reported as "expired".
* Units are converted before subtracting (app/services/units.py): kg <-> g, l <-> ml,
  tsp/tbsp/cup -> ml, and grams <-> millilitres with a per-ingredient density
  (so "0.5 tsp salt" can be taken from "500 g salt"). Counted units (pcs, clove, slice...)
  only match themselves.
* Items that reach 0 are deleted (the table has a `quantity > 0` check).
* Missing ingredients, not enough quantity and unit mismatches are reported, never raised.
* Quantities in the summary are in the recipe's own unit (e.g. "0.5 tsp").
* Only the given user's pantry is read or changed.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import CookedRecipe, PantryItem, Recipe
from app.services.units import conversion_factor, to_base, unit_factor

CENT = Decimal("0.01")

SkipReason = Literal["missing", "not_enough", "unit_mismatch", "expired"]


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Deducted:
    ingredient_id: int
    ingredient: str
    quantity: Decimal
    unit: str


@dataclass
class Skipped:
    ingredient_id: int
    ingredient: str
    reason: SkipReason
    short: Decimal
    unit: str


@dataclass
class CookResult:
    deducted: list[Deducted] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    history_entry: CookedRecipe | None = None


def _new_quantity(item: PantryItem, remaining_base: Decimal) -> tuple[Decimal, str]:
    """Express what is left in the item's own unit. If that needs more than 2 decimals
    (e.g. 1 kg - 5 g = 0.995 kg), switch the item to the base unit (995 g)."""
    factor, base_unit = unit_factor(item.unit)
    in_own_unit = remaining_base / factor
    if in_own_unit == _round(in_own_unit):
        return _round(in_own_unit), item.unit
    return _round(remaining_base), base_unit


def cook_recipe(
    db: Session,
    user_id: int,
    recipe: Recipe,
    servings: int | None = None,
    dry_run: bool = False,
) -> CookResult:
    """Subtract the recipe's ingredients from the user's pantry and log it in the cooking
    history. With dry_run=True nothing is written, only the summary is computed."""
    servings = servings or recipe.servings
    scale = Decimal(servings) / Decimal(recipe.servings or 1)

    ingredient_ids = {link.ingredient_id for link in recipe.ingredients}
    stmt = (
        select(PantryItem)
        .where(PantryItem.user_id == user_id, PantryItem.ingredient_id.in_(ingredient_ids))
        .order_by(PantryItem.expiry_date, PantryItem.id)
    )
    if not dry_run:
        # Lock the rows so two quick clicks can't deduct the same items twice
        stmt = stmt.with_for_update()
    all_items = list(db.scalars(stmt).all())
    today = date.today()
    items = [item for item in all_items if item.expiry_date >= today]
    expired_ids = {item.ingredient_id for item in all_items if item.expiry_date < today}

    # What is left of each pantry item, in its base unit. Updated as we go, so a recipe that
    # lists the same ingredient twice doesn't use the same grams twice.
    left: dict[int, Decimal] = {item.id: to_base(item.quantity, item.unit)[0] for item in items}

    result = CookResult()
    for link in recipe.ingredients:
        name = link.ingredient.name
        recipe_factor, base = unit_factor(link.unit)
        need = link.quantity * scale * recipe_factor  # in `base` (g, ml or the counted unit)

        def in_recipe_unit(amount: Decimal, recipe_factor: Decimal = recipe_factor) -> Decimal:
            return _round(amount / recipe_factor)

        owned = [item for item in items if item.ingredient_id == link.ingredient_id]
        if not owned:
            reason = "expired" if link.ingredient_id in expired_ids else "missing"
            result.skipped.append(
                Skipped(link.ingredient_id, name, reason, in_recipe_unit(need), link.unit)
            )
            continue
        # (item, how many `base` units one unit of the item's base is)
        comparable = [
            (item, factor)
            for item in owned
            if (factor := conversion_factor(unit_factor(item.unit)[1], base, name)) is not None
        ]
        if not comparable:
            result.skipped.append(
                Skipped(link.ingredient_id, name, "unit_mismatch", in_recipe_unit(need), link.unit)
            )
            continue

        taken = Decimal(0)
        for item, factor in comparable:  # already sorted: soonest expiry first
            if taken >= need:
                break
            take = min(left[item.id] * factor, need - taken)
            left[item.id] -= take / factor
            taken += take
        if taken > 0:
            result.deducted.append(
                Deducted(link.ingredient_id, name, in_recipe_unit(taken), link.unit)
            )
        # Ignore differences that disappear when rounded to 2 decimals
        if in_recipe_unit(need - taken) > 0:
            result.skipped.append(
                Skipped(link.ingredient_id, name, "not_enough", in_recipe_unit(need - taken), link.unit)
            )

    if dry_run:
        return result

    for item in items:
        before = to_base(item.quantity, item.unit)[0]
        if left[item.id] == before:
            continue
        if _round(left[item.id]) <= 0:
            db.delete(item)
        else:
            item.quantity, item.unit = _new_quantity(item, left[item.id])

    entry = CookedRecipe(user_id=user_id, recipe_id=recipe.id, servings=servings)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    result.history_entry = entry
    return result


def user_pantry(db: Session, user_id: int) -> list[PantryItem]:
    """Same items and order as GET /pantry."""
    return list(
        db.scalars(
            select(PantryItem)
            .options(joinedload(PantryItem.ingredient))
            .where(PantryItem.user_id == user_id)
            .order_by(PantryItem.expiry_date, PantryItem.id)
        ).all()
    )
