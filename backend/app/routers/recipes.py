from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import and_, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models import Recipe, RecipeFavorite, RecipeIngredient, RecipePin, RecipeSuggestion, User
from app.schemas.recipe import MadeRequest, MadeResult, RecipePage, RecipeRead
from app.services.cooking import cook_recipe, user_pantry
from app.services.diet import Diet, matches_diets
from app.services.gemini_recipes import generate_zero_waste_recipes
from app.services.urgency import soonest_expiry_by_name, urgency_score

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


def recipe_filter(diets: list[Diet] | None, max_minutes: int | None):
    """SQL condition for the Recipes page filters: diets (all must match) and total time."""
    condition = matches_diets(diets or [])
    if max_minutes is not None:
        condition = and_(condition, Recipe.prep_time_minutes + Recipe.cook_time_minutes <= max_minutes)
    return condition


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
    # pinned recipes first (most recently pinned on top), then the others,
    # the ones that use the soonest-expiring pantry items first
    items: list[RecipeCard]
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
    db: Session, user_id: int, diets: list[Diet] | None = None, max_minutes: int | None = None
) -> CurrentRecipes:
    """Pinned recipes first, then active generated recipes, most urgent first: the ones that use
    the most pantry items expiring soonest (see app.services.urgency), newest first on a tie.
    With `diets` / `max_minutes`, only the recipes that fit all of them."""
    diet_filter = recipe_filter(diets, max_minutes)
    cutoff = datetime.now(timezone.utc) - RECIPE_TTL

    pinned = db.execute(
        select(Recipe, RecipePin.pinned_at)
        .join(RecipePin, RecipePin.recipe_id == Recipe.id)
        .where(RecipePin.user_id == user_id, diet_filter)
        .options(WITH_INGREDIENTS)
        .order_by(RecipePin.pinned_at.desc())
    ).all()
    pinned_ids = {recipe.id for recipe, _ in pinned}

    # Newest first here; the stable sort below keeps this order between equally urgent recipes
    suggested = db.scalars(
        select(Recipe)
        .join(RecipeSuggestion, RecipeSuggestion.recipe_id == Recipe.id)
        .where(RecipeSuggestion.user_id == user_id, RecipeSuggestion.generated_at >= cutoff, diet_filter)
        .options(WITH_INGREDIENTS)
        .order_by(RecipeSuggestion.generated_at.desc(), Recipe.id.desc())
    ).all()
    # Gemini's order is not reliable: put the recipes that save the most soon-to-expire food first
    soonest = soonest_expiry_by_name(user_pantry(db, user_id))
    today = date.today()
    suggested = sorted(suggested, key=lambda recipe: -urgency_score(recipe, soonest, today))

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


def _suggest(db: Session, user_id: int, recipe_id: int, now: datetime) -> None:
    """Show a recipe on the user's Recipes page. Upsert: parallel requests (or the fallback
    recipes) can suggest the same recipe again."""
    db.execute(
        pg_insert(RecipeSuggestion)
        .values(user_id=user_id, recipe_id=recipe_id, generated_at=now)
        .on_conflict_do_update(
            index_elements=[RecipeSuggestion.user_id, RecipeSuggestion.recipe_id],
            set_={"generated_at": now},
        )
    )


def pick_recipes(
    db: Session,
    user: User,
    diets: list[Diet] | None = None,
    max_minutes: int | None = None,
    lang: str = "en",
    count: int = 6,
    variant: int | None = None,
) -> list[Recipe]:
    """Generate zero-waste recipes from the user's pantry using Gemini, respecting the filters."""
    return generate_zero_waste_recipes(db, user, diets or [], max_minutes, lang, count, variant)


@router.get("", response_model=RecipePage)
def list_recipes(
    q: str | None = Query(default=None, description="Search by recipe name"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    diets: list[Diet] = Depends(diet_query),
    max_minutes: int | None = Depends(max_minutes_query),
    db: Session = Depends(get_db),
) -> RecipePage:
    """Predefined recipes, in alphabetical order, paginated.
    Filter by diet with ?diet=vegan and by total time with ?max_minutes=30."""
    stmt = select(Recipe)
    if diets or max_minutes is not None:
        stmt = stmt.where(recipe_filter(diets, max_minutes))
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
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CurrentRecipes:
    """What the Recipes page shows: pinned recipes + recipes generated in the last 15 minutes.
    With ?diet=... and ?max_minutes=..., only the recipes that fit the filters."""
    return _current_recipes(db, user.id, diets, max_minutes)


@router.post("/generate", response_model=CurrentRecipes)
def generate_recipes(
    diets: list[Diet] = Depends(diet_query),
    max_minutes: int | None = Depends(max_minutes_query),
    lang: Literal["en", "ro"] = Query(default="en", description="Language of the new recipes (the app's language)"),
    count: int = Query(default=6, ge=1, le=6, description="How many recipes to generate (fewer = faster)"),
    variant: int | None = Query(
        default=None, ge=0, le=2, description="Kind of dish: 0 main courses, 1 soups/salads/light meals, 2 breakfasts/snacks/desserts"
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CurrentRecipes:
    """"Generate recipes": adds `count` new recipes (6 by default) on top of existing (non-expired) ones. Pins and active recipes are kept.
    With ?diet=... / ?max_minutes=..., Gemini only makes recipes that fit, and the answer is filtered the same way."""
    now = datetime.now(timezone.utc)
    # Ștergem DOAR sugestiile expirate (mai vechi de 15 min), păstrăm ce e deja generat și activ
    db.execute(
        delete(RecipeSuggestion).where(RecipeSuggestion.generated_at < now - RECIPE_TTL)
    )
    for recipe in pick_recipes(db, user, diets, max_minutes, lang, count, variant):
        _suggest(db, user.id, recipe.id, now)
    db.commit()
    return _current_recipes(db, user.id, diets, max_minutes)


# How many saved recipes "Generate recipes" shows instantly, before Gemini answers
SAVED_SUGGESTIONS = 3


@router.post("/suggest-saved", response_model=CurrentRecipes)
def suggest_saved_recipes(
    diets: list[Diet] = Depends(diet_query),
    max_minutes: int | None = Depends(max_minutes_query),
    lang: Literal["en", "ro"] = Query(default="en", description="Only recipes written in this language"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CurrentRecipes:
    """Instant part of "Generate recipes": adds the recipes already in the database (predefined or
    generated before) that use the most soon-to-expire pantry items, in the app's language.
    No Gemini call, so it answers in milliseconds; the new AI recipes are added by /generate."""
    now = datetime.now(timezone.utc)
    already_shown = set(
        db.scalars(
            select(RecipeSuggestion.recipe_id).where(
                RecipeSuggestion.user_id == user.id, RecipeSuggestion.generated_at >= now - RECIPE_TTL
            )
        ).all()
    )
    candidates = db.scalars(
        select(Recipe).where(Recipe.language == lang, recipe_filter(diets, max_minutes)).options(WITH_INGREDIENTS)
    ).all()
    soonest = soonest_expiry_by_name(user_pantry(db, user.id))
    today = date.today()
    scored = [
        (urgency_score(recipe, soonest, today), recipe)
        for recipe in candidates
        if recipe.id not in already_shown
    ]
    # Only recipes that use at least one (non-expired) pantry item, most urgent first
    best = sorted((pair for pair in scored if pair[0] > 0), key=lambda pair: (-pair[0], pair[1].id))
    for _, recipe in best[:SAVED_SUGGESTIONS]:
        _suggest(db, user.id, recipe.id, now)
    db.commit()
    return _current_recipes(db, user.id, diets, max_minutes)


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
