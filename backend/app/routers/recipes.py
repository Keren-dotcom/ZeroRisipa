from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import and_, delete, func, select
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.orm import Session, selectinload

from app.core.deps import get_current_user, get_optional_user
from app.db.session import get_db
from app.models import (
    CustomFilter,
    Ingredient,
    Recipe,
    RecipeFavorite,
    RecipeIngredient,
    RecipePin,
    RecipeSuggestion,
    User,
)
from app.schemas.recipe import MadeRequest, MadeResult, RecipePage, RecipeRead
from app.services.cooking import cook_recipe, user_pantry
from app.services.diet import Diet, matches_diets
from app.services.gemini_recipes import generate_zero_waste_recipes

router = APIRouter(prefix="/recipes", tags=["recipes"])

# How long generated (unpinned) recipes stay visible after pressing "Generate recipes"
RECIPE_TTL = timedelta(minutes=15)

# Load each recipe's ingredients (and their categories) in one go; diet_tags needs them
WITH_INGREDIENTS = selectinload(Recipe.ingredients).joinedload(RecipeIngredient.ingredient)


def diet_query(
    diet: list[Diet] = Query(
        default=[],
        description="Only recipes that fit ALL these diets (repeat the parameter: ?diet=vegan&diet=gluten_free)",
    ),
) -> list[Diet]:
    return diet


def max_minutes_query(
    max_minutes: int | None = Query(
        default=None,
        ge=1,
        le=600,
        description="Only recipes whose total time (prep + cook) is at most this many minutes",
    ),
) -> int | None:
    return max_minutes


def custom_filter_condition(
    db: Session, user_id: int | None, filter_ids: list[int]
) -> ColumnElement[bool]:
    """SQL condition for saved filters, after verifying the filters belong to this user."""
    if not filter_ids:
        return and_(True)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated or the token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if any(filter_id < 1 for filter_id in filter_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid filter_id"
        )

    unique_ids = set(filter_ids)
    filters = db.scalars(
        select(CustomFilter).where(
            CustomFilter.user_id == user_id, CustomFilter.id.in_(unique_ids)
        )
    ).all()
    if len(filters) != len(unique_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Filter not found")

    excluded_categories = {
        category.strip().lower()
        for custom_filter in filters
        for category in custom_filter.excluded_categories
    }
    excluded_ingredient_ids = {
        ingredient_id
        for custom_filter in filters
        for ingredient_id in custom_filter.excluded_ingredient_ids
    }
    conditions: list[ColumnElement[bool]] = []
    if excluded_categories:
        excluded_category_recipe = (
            select(RecipeIngredient.recipe_id)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(
                RecipeIngredient.recipe_id == Recipe.id,
                func.lower(func.trim(Ingredient.category)).in_(excluded_categories),
            )
        )
        conditions.append(~excluded_category_recipe.exists())
    if excluded_ingredient_ids:
        excluded_ingredient_recipe = select(RecipeIngredient.recipe_id).where(
            RecipeIngredient.recipe_id == Recipe.id,
            RecipeIngredient.ingredient_id.in_(excluded_ingredient_ids),
        )
        conditions.append(~excluded_ingredient_recipe.exists())
    return and_(True, *conditions)


def recipe_filter(
    diets: list[Diet] | None,
    max_minutes: int | None,
    saved_filter: ColumnElement[bool] | None = None,
) -> ColumnElement[bool]:
    """SQL condition for diet, time, and saved recipe filters."""
    conditions = [matches_diets(diets or [])]
    if max_minutes is not None:
        conditions.append(
            Recipe.prep_time_minutes + Recipe.cook_time_minutes <= max_minutes
        )
    if saved_filter is not None:
        conditions.append(saved_filter)
    return and_(*conditions)


class RecipeCard(BaseModel):
    id: int
    name: str
    description: str | None = None
    servings: int
    prep_time_minutes: int
    cook_time_minutes: int = 0
    is_pinned: bool = False
    pinned_at: datetime | None = None
    is_favorite: bool = False
    diet_tags: list[str] = []


class CurrentRecipes(BaseModel):
    items: list[RecipeCard]  # pinned recipes first (most recently pinned on top), then the others
    ttl_minutes: int


def _card(recipe: Recipe, pinned_at: datetime | None = None, is_favorite: bool = False) -> RecipeCard:
    return RecipeCard(
        id=recipe.id,
        name=recipe.name,
        description=recipe.description,
        servings=recipe.servings,
        prep_time_minutes=recipe.prep_time_minutes,
        cook_time_minutes=recipe.cook_time_minutes,
        is_pinned=pinned_at is not None,
        pinned_at=pinned_at,
        is_favorite=is_favorite,
        diet_tags=recipe.diet_tags,
    )


def _current_recipes(
    db: Session,
    user_id: int,
    diets: list[Diet] | None = None,
    max_minutes: int | None = None,
    filter_ids: list[int] | None = None,
) -> CurrentRecipes:
    """Pinned recipes first, then active generated recipes ordered newest-first.
    With diet, time, or saved filters, only matching recipes are returned."""
    saved_filter = custom_filter_condition(db, user_id, filter_ids or [])
    diet_filter = recipe_filter(diets, max_minutes, saved_filter)
    cutoff = datetime.now(timezone.utc) - RECIPE_TTL

    pinned = db.execute(
        select(Recipe, RecipePin.pinned_at)
        .join(RecipePin, RecipePin.recipe_id == Recipe.id)
        .where(RecipePin.user_id == user_id, diet_filter)
        .options(WITH_INGREDIENTS)
        .order_by(RecipePin.pinned_at.desc())
    ).all()
    pinned_ids = {recipe.id for recipe, _ in pinned}

    # Ordonăm descrescător după generated_at și id ca ultimele generate să fie primele sub cele pinned
    suggested = db.scalars(
        select(Recipe)
        .join(RecipeSuggestion, RecipeSuggestion.recipe_id == Recipe.id)
        .where(RecipeSuggestion.user_id == user_id, RecipeSuggestion.generated_at >= cutoff, diet_filter)
        .options(WITH_INGREDIENTS)
        .order_by(RecipeSuggestion.generated_at.desc(), Recipe.id.desc())
    ).all()

    favorite_ids = set(
        db.scalars(select(RecipeFavorite.recipe_id).where(RecipeFavorite.user_id == user_id)).all()
    )

    items = [_card(recipe, pinned_at, recipe.id in favorite_ids) for recipe, pinned_at in pinned]
    items += [
        _card(recipe, is_favorite=recipe.id in favorite_ids)
        for recipe in suggested
        if recipe.id not in pinned_ids
    ]
    return CurrentRecipes(items=items, ttl_minutes=int(RECIPE_TTL.total_seconds() // 60))


def pick_recipes(
    db: Session, user: User, diets: list[Diet] | None = None, max_minutes: int | None = None
) -> list[Recipe]:
    """Generate zero-waste recipes from the user's pantry using Gemini, respecting the filters."""
    return generate_zero_waste_recipes(db, user, diets or [], max_minutes)


@router.get("", response_model=RecipePage)
def list_recipes(
    q: str | None = Query(default=None, description="Search by recipe name"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    diets: list[Diet] = Depends(diet_query),
    max_minutes: int | None = Depends(max_minutes_query),
    filter_ids: list[int] = Query(
        default=[],
        alias="filter_id",
        description="Only recipes matching these saved filters (repeat the parameter to combine filters)",
    ),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> RecipePage:
    """Predefined recipes, in alphabetical order, paginated.
    Filter by diet, total time, and one or more saved filters."""
    saved_filter = custom_filter_condition(
        db, user.id if user is not None else None, filter_ids
    )
    recipe_condition = recipe_filter(diets, max_minutes, saved_filter)
    stmt = select(Recipe)
    if diets or max_minutes is not None or filter_ids:
        stmt = stmt.where(recipe_condition)
    if q:
        stmt = stmt.where(Recipe.name.ilike(f"%{q.strip()}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(
        stmt.options(WITH_INGREDIENTS).order_by(Recipe.name, Recipe.id).limit(limit).offset(offset)
    ).all()
    return RecipePage(items=items, total=total, limit=limit, offset=offset)


# NOTE: "/current" and "/generate" must stay above "/{recipe_id}", otherwise FastAPI tries to read "current" as an id.
@router.get("/current", response_model=CurrentRecipes)
def current_recipes(
    diets: list[Diet] = Depends(diet_query),
    max_minutes: int | None = Depends(max_minutes_query),
    filter_ids: list[int] = Query(default=[], alias="filter_id"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CurrentRecipes:
    """What the Recipes page shows: pinned recipes + recipes generated in the last 15 minutes.
    With diet, time, and saved filters, only matching recipes are returned."""
    return _current_recipes(db, user.id, diets, max_minutes, filter_ids)


@router.post("/generate", response_model=CurrentRecipes)
def generate_recipes(
    diets: list[Diet] = Depends(diet_query),
    max_minutes: int | None = Depends(max_minutes_query),
    filter_ids: list[int] = Query(default=[], alias="filter_id"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CurrentRecipes:
    """"Generate recipes": adds 6 new recipes on top of existing (non-expired) ones. Pins and active recipes are kept.
    With diet, time, and saved filters, only matching recipes are returned."""
    custom_filter_condition(db, user.id, filter_ids)
    now = datetime.now(timezone.utc)
    # Ștergem DOAR sugestiile expirate (mai vechi de 15 min), păstrăm ce e deja generat și activ
    db.execute(
        delete(RecipeSuggestion).where(RecipeSuggestion.generated_at < now - RECIPE_TTL)
    )
    for recipe in pick_recipes(db, user, diets, max_minutes):
        db.add(RecipeSuggestion(user_id=user.id, recipe_id=recipe.id, generated_at=now))
    db.commit()
    return _current_recipes(db, user.id, diets, max_minutes, filter_ids)


@router.get("/{recipe_id}", response_model=RecipeRead)
def get_recipe(recipe_id: int, db: Session = Depends(get_db)) -> Recipe:
    """A recipe, with its ingredients and quantities."""
    recipe = db.scalar(
        select(Recipe)
        .where(Recipe.id == recipe_id)
        .options(WITH_INGREDIENTS)
    )
    if recipe is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
    return recipe


@router.put("/{recipe_id}/pin", status_code=status.HTTP_204_NO_CONTENT)
def pin_recipe(recipe_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> None:
    """Pin a recipe. Pinning an already pinned recipe does nothing."""
    if db.get(Recipe, recipe_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
    if db.get(RecipePin, (user.id, recipe_id)) is None:
        db.add(RecipePin(user_id=user.id, recipe_id=recipe_id))
        db.commit()


@router.delete("/{recipe_id}/pin", status_code=status.HTTP_204_NO_CONTENT)
def unpin_recipe(recipe_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> None:
    """Remove the pin. Does nothing if the recipe was not pinned."""
    db.execute(delete(RecipePin).where(RecipePin.user_id == user.id, RecipePin.recipe_id == recipe_id))
    db.commit()


@router.post("/{recipe_id}/made", response_model=MadeResult)
def mark_recipe_made(
    recipe_id: int,
    payload: MadeRequest | None = None,
    dry_run: bool = Query(default=False, description="Only show what would be deducted, change nothing"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MadeResult:
    """"Made": subtract the recipe's ingredients from the pantry (soonest-expiring items first)
    and add the recipe to the cooking history. Missing or insufficient ingredients are listed
    in `skipped` instead of failing. With ?dry_run=true nothing is saved (used for the
    confirmation dialog)."""
    recipe = db.scalar(
        select(Recipe)
        .where(Recipe.id == recipe_id)
        .options(selectinload(Recipe.ingredients).joinedload(RecipeIngredient.ingredient))
    )
    if recipe is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
    servings = (payload.servings if payload else None) or recipe.servings
    result = cook_recipe(db, user.id, recipe, servings=servings, dry_run=dry_run)
    return MadeResult(
        dry_run=dry_run,
        servings=servings,
        deducted=[vars(d) for d in result.deducted],
        skipped=[vars(s) for s in result.skipped],
        pantry=user_pantry(db, user.id),
        history_id=result.history_entry.id if result.history_entry else None,
    )
