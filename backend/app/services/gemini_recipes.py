from datetime import date
from decimal import Decimal
import logging
import time

from fastapi import HTTPException, status
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models import Ingredient, PantryItem, Recipe, RecipeIngredient,RecipeSuggestion, User
from app.services.diet import (
    CATEGORY_TO_GROUP,
    DIET_RULES,
    Diet,
    diet_group,
    ingredient_allowed,
    matches_diets,
    tags_for_categories,
)

logger = logging.getLogger(__name__)


# --- Scheme Pydantic pentru Structured Output de la Gemini ---
class GeneratedIngredientSchema(BaseModel):
    name: str = Field(description="Numele ingredientului cu litere mici, la singular/forma de bază (ex: 'egg', 'milk', 'tomato')")
    quantity: float = Field(description="Cantitatea necesară în rețetă (număr pozitiv, strict mai mare decât 0)")
    unit: str = Field(description="Unitatea de măsură (ex: 'g', 'ml', 'pcs', 'tbsp')")
    # Used to compute the recipe's diet tags (vegan, gluten-free...) for new ingredients
    category: str = Field(
        default="",
        description="Ingredient category, exactly one of: " + ", ".join(sorted(CATEGORY_TO_GROUP)),
    )


class GeneratedRecipeSchema(BaseModel):
    name: str = Field(description="Titlul rețetei (maxim 140 caractere)")
    description: str = Field(description="O descriere scurtă (1-2 propoziții) despre rețetă și ce ingrediente salvăm de la expirare")
    servings: int = Field(description="Numărul de porții (între 1 și 12)")
    prep_time_minutes: int = Field(description="Timpul de pregătire la rece: spălat, tocat, amestecat, în minute (>= 0)")
    cook_time_minutes: int = Field(description="Timpul efectiv de gătire termică: prăjit, fiert, copt, în minute (0 dacă nu necesită gătire)")
    ingredients: list[GeneratedIngredientSchema]
    steps: list[str] = Field(description="Lista pașilor de preparare, în ordine")


class GeneratedRecipesListSchema(BaseModel):
    recipes: list[GeneratedRecipeSchema] = Field(description="The generated recipes")


# --- Funcții ajutătoare pentru baza de date ---
def _get_or_create_ingredient(
    db: Session, user_id: int, raw_name: str, default_unit: str, category: str = ""
) -> Ingredient:
    """Caută ingredientul în catalogul comun sau în cel al userului; dacă nu există, îl creează."""
    clean_name = raw_name.strip().lower()[:100]
    clean_unit = (default_unit.strip() or "pcs")[:20]
    # Only categories we know are kept; anything else counts as unknown (no diet tags)
    clean_category = category.strip().lower() if diet_group(category) else None

    # 1. Căutăm mai întâi în catalogul comun (owner_id IS NULL)
    shared = db.scalar(
        select(Ingredient).where(
            Ingredient.owner_id.is_(None),
            Ingredient.name == clean_name,
        )
    )
    if shared is not None:
        return shared

    # 2. Căutăm în ingredientele proprii ale utilizatorului
    personal = db.scalar(
        select(Ingredient).where(
            Ingredient.owner_id == user_id,
            Ingredient.name == clean_name,
        )
    )
    if personal is not None:
        # The user's own ingredients often have no category (added from the Pantry page):
        # take Gemini's, so recipes using them can get diet tags. A known category is kept.
        if diet_group(personal.category) is None and clean_category:
            personal.category = clean_category
        return personal

    # 3. Dacă nu există deloc (ex. un ingredient lipsă sugerat de AI), îl creăm pentru user
    new_ing = Ingredient(
        name=clean_name,
        category=clean_category or "ai-suggested",
        default_unit=clean_unit,
        owner_id=user_id,
    )
    db.add(new_ing)
    db.flush()  # obținem new_ing.id fără a face încă commit final
    return new_ing


def _get_unique_recipe_name(db: Session, base_name: str) -> str:
    """Asigură unicitatea numelui rețetei în tabela `recipes` (unde `name` este UNIQUE)."""
    clean_name = base_name.strip()[:140]
    candidate = clean_name
    counter = 2
    while db.scalar(select(Recipe.id).where(Recipe.name == candidate)) is not None:
        suffix = f" ({counter})"
        candidate = f"{clean_name[: 150 - len(suffix)]}{suffix}"
        counter += 1
    return candidate



# --- Calling Gemini ---
# How many recipes one press of "Generate recipes" asks for. The answer time grows with the
# length of the answer, so fewer, shorter recipes come back much faster.
RECIPES_PER_GENERATION = 3

# Models tried in order. Only models that exist on the Gemini API: an unknown name costs a
# round trip for nothing. The fastest ("lite") models first.
GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
    "gemini-2.5-flash-lite",
]
# How long one model may take. The SDK also sends this to Google as the server deadline
# (X-Server-Timeout). A normal answer takes a few seconds; this is only the worst case.
GEMINI_REQUEST_TIMEOUT_S = 20
# Total time for all attempts together.
GEMINI_TOTAL_BUDGET_S = 25
# Don't start another model with less time than this left: it would only time out.
GEMINI_MIN_ATTEMPT_S = 5

MSG_TIMEOUT = "The AI took too long to answer. Please try again in a minute."
MSG_BUSY = "The AI service is busy or out of free quota right now. Please try again in a minute."
MSG_KEY = "The Gemini API key on the server is invalid or has no access. Ask the team to check GEMINI_API_KEY."
MSG_FAILED = "Could not generate recipes with AI right now. Please try again."


def _thinking_config(model: str) -> types.ThinkingConfig:
    """As little "thinking" as possible: it is the slowest part and recipes don't need it.
    Gemini 2.5 turns it off with thinking_budget=0; newer models reject that and take thinking_level."""
    if "2.5" in model:
        return types.ThinkingConfig(thinking_budget=0)
    return types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)


def _is_timeout(e: Exception) -> bool:
    if isinstance(e, errors.APIError):
        return e.code in (408, 504) or "DEADLINE_EXCEEDED" in str(e)
    return "timeout" in type(e).__name__.lower() or "timed out" in str(e).lower()


def _ask_gemini(api_key: str, prompt: str) -> GeneratedRecipesListSchema:
    """Asks the models in GEMINI_MODELS one after the other until one answers, within a time budget.
    Raises an HTTPException with a short message the user can understand."""
    client = genai.Client(
        api_key=api_key,
        # Milliseconds. No automatic retries: we move to the next model instead.
        http_options=types.HttpOptions(api_version="v1beta", timeout=GEMINI_REQUEST_TIMEOUT_S * 1000),
    )
    started = time.monotonic()
    errors_seen: list[Exception] = []

    for model in GEMINI_MODELS:
        left = GEMINI_TOTAL_BUDGET_S - (time.monotonic() - started)
        if left < GEMINI_MIN_ATTEMPT_S:
            logger.warning("Gemini time budget used up, not trying %s", model)
            break
        timeout_s = int(min(GEMINI_REQUEST_TIMEOUT_S, left))
        thinking: types.ThinkingConfig | None = _thinking_config(model)

        # At most 2 calls per model: the second one only if the model rejected the thinking setting
        for _ in range(2):
            t0 = time.monotonic()
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=GeneratedRecipesListSchema,
                        temperature=0.4,
                        thinking_config=thinking,
                        http_options=types.HttpOptions(timeout=timeout_s * 1000),
                    ),
                )
                parsed = GeneratedRecipesListSchema.model_validate_json(response.text or "")
                logger.info("Gemini %s answered in %.1f s", model, time.monotonic() - t0)
                return parsed
            except errors.ClientError as e:
                if e.code == 400 and thinking is not None and "think" in str(e).lower():
                    logger.info("Model %s doesn't take this thinking setting, retrying without it", model)
                    thinking = None
                    continue
                errors_seen.append(e)
                logger.warning("Gemini %s failed after %.1f s: %s", model, time.monotonic() - t0, e)
                if e.code in (401, 403) or (e.code == 400 and "api key" in str(e).lower()):
                    # A bad key fails the same way on every model: stop now
                    raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=MSG_KEY)
                break
            except Exception as e:  # timeouts, 5xx, network errors, invalid JSON
                errors_seen.append(e)
                logger.warning("Gemini %s failed after %.1f s: %s", model, time.monotonic() - t0, e)
                if _is_timeout(e):
                    # The next models are not faster: trying them would only make the user wait more
                    raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=MSG_TIMEOUT)
                break

    logger.error("No Gemini model could generate recipes (%.1f s): %s", time.monotonic() - started, errors_seen)
    if errors_seen and all(_is_timeout(e) for e in errors_seen):
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=MSG_TIMEOUT)
    if any(isinstance(e, errors.APIError) and e.code in (429, 503) for e in errors_seen):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=MSG_BUSY)
    raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=MSG_FAILED)


# --- Funcția principală apelată din router ---
def _fallback_recipes(db: Session, diets: list[Diet], max_minutes: int | None) -> list[Recipe]:
    """A few predefined recipes (that fit the filters), when there is nothing to send to Gemini."""
    stmt = select(Recipe).where(matches_diets(diets))
    if max_minutes is not None:
        stmt = stmt.where(Recipe.prep_time_minutes + Recipe.cook_time_minutes <= max_minutes)
    stmt = stmt.order_by(Recipe.name, Recipe.id).limit(3)
    return list(db.scalars(stmt).all())


def generate_zero_waste_recipes(
    db: Session, user: User, diets: list[Diet] | None = None, max_minutes: int | None = None
) -> list[Recipe]:
    diets = list(dict.fromkeys(diets or []))  # unique, order kept
    settings = get_settings()
    if not settings.gemini_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GEMINI_API_KEY is not configured on the server.",
        )

    # 1. Luăm ingredientele din cămara utilizatorului, sortate după data expirării (cele mai urgente primele)
    pantry_items = db.scalars(
        select(PantryItem)
        # Expired items are not offered to the AI: they shouldn't be eaten
        .where(PantryItem.user_id == user.id, PantryItem.expiry_date >= date.today())
        .options(joinedload(PantryItem.ingredient))
        .order_by(PantryItem.expiry_date.asc())
    ).all()

    if diets:
        # Pantry items the diet doesn't allow are not offered to Gemini. Items with an
        # unknown category are still offered; the check after generation catches mistakes.
        pantry_items = [
            item
            for item in pantry_items
            if diet_group(item.ingredient.category) is None
            or ingredient_allowed(item.ingredient.category, diets)
        ]

    # Dacă userul are cămara goală, returnăm rețetele predefinite din DB ca fallback
    if not pantry_items:
        return _fallback_recipes(db, diets, max_minutes)

    today = date.today()
    pantry_lines = []
    for item in pantry_items:
        days_left = (item.expiry_date - today).days
        if days_left == 0:
            urgency = "EXPIRES TODAY"
        elif days_left == 1:
            urgency = "expires tomorrow"
        else:
            urgency = f"expires in {days_left} days"

        pantry_lines.append(
            f"- {item.ingredient.name}: {item.quantity} {item.unit} ({urgency})"
        )

    pantry_summary = "\n".join(pantry_lines)

    # Luăm numele rețetelor deja existente ale userului ca AI-ul să nu le repete
    existing_names = list(
        db.scalars(
            select(Recipe.name)
            .join(RecipeSuggestion, RecipeSuggestion.recipe_id == Recipe.id)
            .where(RecipeSuggestion.user_id == user.id)
        ).all()
    )
    avoid_clause = ""
    if existing_names:
        avoid_clause = (
            "\n5. Do NOT repeat or slightly rename any of these already generated recipes: "
            + ", ".join(existing_names[:15])
            + "."
        )

    diet_clause = ""
    if diets:
        diet_clause = (
            "\n6. DIET (mandatory): every recipe must follow ALL of these rules, including the extra ingredients you add: "
            + "; ".join(DIET_RULES[d] for d in diets)
            + ". If a pantry item breaks these rules, do not use it."
        )
    time_clause = ""
    if max_minutes is not None:
        time_clause = (
            f"\n8. TIME (mandatory): every recipe must be ready in at most {max_minutes} minutes in total"
            " (prep_time_minutes + cook_time_minutes). Give honest times."
        )
    category_clause = (
        "\n7. For every ingredient, give its category, exactly one of: "
        + ", ".join(sorted(CATEGORY_TO_GROUP))
        + " (e.g. tuna -> fish, butter -> dairy, honey -> honey, lentils -> legumes,"
        + " flour/bread/pasta/oats -> grains, rice/corn/buckwheat -> gluten-free grains, soy sauce -> condiments)."
    )

    prompt = f"""
You are a smart zero-waste culinary assistant for a student pantry app.
Here are the ingredients currently in the user's pantry, sorted by expiration urgency:
{pantry_summary}

Task:
1. Generate {RECIPES_PER_GENERATION} distinct, practical, delicious recipes that MAXIMIZE the use of ingredients expiring soonest (especially items expiring today, tomorrow, or in the next 3 days).
2. Keep the ingredient names simple, lowercase, and matching the pantry names whenever used (e.g., use exact names like '{pantry_items[0].ingredient.name}'), using compatible units (g, ml, pcs, tbsp, tsp) so the frontend can match quantities accurately.
3. If a recipe needs 1 or 2 common missing ingredients (like salt, olive oil, garlic, or a missing vegetable) to make the dish complete, include them in the ingredients list as well.
4. Write clear, step-by-step instructions in English: at most 5 short steps per recipe, and a one-sentence description. Be concise.{avoid_clause}{diet_clause}{category_clause}{time_clause}
"""

    parsed = _ask_gemini(settings.gemini_api_key, prompt)

    # 2. Salvăm rețetele generate în PostgreSQL ca rânduri în `recipes` și `recipe_ingredients`
    created_recipes: list[Recipe] = []

    for gen_recipe in parsed.recipes:
        total_minutes = max(0, gen_recipe.prep_time_minutes) + max(0, gen_recipe.cook_time_minutes)
        if max_minutes is not None and total_minutes > max_minutes:
            logger.warning(
                "Dropped generated recipe %r: %s min is over the %s min limit",
                gen_recipe.name,
                total_minutes,
                max_minutes,
            )
            continue

        # Resolve the ingredients first, so the recipe can be checked against the diets
        resolved: list[tuple[Ingredient, GeneratedIngredientSchema]] = []
        seen_ingredient_ids: set[int] = set()
        for gen_ing in gen_recipe.ingredients:
            ing_obj = _get_or_create_ingredient(
                db=db,
                user_id=user.id,
                raw_name=gen_ing.name,
                default_unit=gen_ing.unit,
                category=gen_ing.category,
            )
            # Evităm duplicatele de ingredient în aceeași rețetă (cheie primară compusă recipe_id + ingredient_id)
            if ing_obj.id in seen_ingredient_ids:
                continue
            seen_ingredient_ids.add(ing_obj.id)
            resolved.append((ing_obj, gen_ing))

        if diets:
            tags = tags_for_categories(ing.category for ing, _ in resolved)
            if not all(d.value in tags for d in diets):
                logger.warning(
                    "Dropped generated recipe %r: tags %s don't fit diets %s (ingredients: %s)",
                    gen_recipe.name,
                    tags,
                    [d.value for d in diets],
                    ", ".join(f"{ing.name} [{ing.category}]" for ing, _ in resolved),
                )
                continue

        unique_name = _get_unique_recipe_name(db, gen_recipe.name)
        instructions_text = "\n".join(
            step.strip() for step in gen_recipe.steps if step.strip()
        )

        db_recipe = Recipe(
            name=unique_name,
            description=gen_recipe.description.strip(),
            instructions=instructions_text or "Follow standard preparation steps.",
            servings=max(1, gen_recipe.servings),
            prep_time_minutes=max(0, gen_recipe.prep_time_minutes),
            cook_time_minutes=max(0, gen_recipe.cook_time_minutes),
        )
        db.add(db_recipe)
        db.flush()  # obținem db_recipe.id

        for ing_obj, gen_ing in resolved:
            qty = Decimal(str(round(max(0.01, gen_ing.quantity), 2)))
            link = RecipeIngredient(
                recipe_id=db_recipe.id,
                ingredient_id=ing_obj.id,
                quantity=qty,
                unit=(gen_ing.unit.strip() or ing_obj.default_unit)[:20],
            )
            db.add(link)

        created_recipes.append(db_recipe)

    db.flush()
    return created_recipes