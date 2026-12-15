from datetime import date
from decimal import Decimal
import logging
import time
import itertools

from fastapi import HTTPException, status
from google import genai
from google.genai import types, errors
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
TOTAL_BUDGET_SECONDS = 150         # după atât timp renunțăm, indiferent de modele
NON_RETRYABLE_CODES = {400, 401, 403}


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


# --- Funcția principală apelată din router ---
def _fallback_recipes(db: Session, diets: list[Diet], max_minutes: int | None) -> list[Recipe]:
    """A few predefined recipes (that fit the filters), when there is nothing to send to Gemini."""
    stmt = select(Recipe).where(matches_diets(diets))
    if max_minutes is not None:
        stmt = stmt.where(Recipe.prep_time_minutes + Recipe.cook_time_minutes <= max_minutes)
    stmt = stmt.order_by(Recipe.name, Recipe.id).limit(3)
    return list(db.scalars(stmt).all())


# Languages the recipes can be written in (the app's language switcher)
RECIPE_LANGUAGES = {"en": "English", "ro": "Romanian"}


# Kind of dish asked for in each parallel request, so the requests don't suggest the same thing
VARIANT_FOCUS = [
    "main courses (lunch or dinner)",
    "soups, salads, bowls or other light meals",
    "breakfasts, snacks, sandwiches or desserts",
]


def _variant_clause(variant: int | None) -> str:
    if variant is None or not 0 <= variant < len(VARIANT_FOCUS):
        return ""
    return f" (only {VARIANT_FOCUS[variant]})"


def _thinking_config(model_name: str) -> types.ThinkingConfig | None:
    """Gemini 3 models "think" before answering by default, which made every call run past the
    deadline (504). Writing recipes needs little reasoning, so keep it minimal.
    The -latest aliases get no setting: we don't know which generation they point to."""
    if model_name.startswith("gemini-3"):
        return types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)
    return None


def generate_zero_waste_recipes(
    db: Session,
    user: User,
    diets: list[Diet] | None = None,
    max_minutes: int | None = None,
    lang: str = "en",
    count: int = 6,
    variant: int | None = None,
) -> list[Recipe]:
    """`count` new recipes from the user's pantry. Fewer recipes = a shorter answer = faster:
    the Recipes page asks for 2 recipes 3 times in parallel, each with a different `variant`
    (kind of dish), so the first ones show up after a few seconds and they don't repeat each other."""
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
    language = RECIPE_LANGUAGES.get(lang, "English")
    language_clause = f"\n4. Write the recipe name, the description and clear, step-by-step instructions in {language}."
    if language != "English":
        # Ingredient names must stay as in the pantry, or the app can't match them
        language_clause += (
            f" Only the ingredient names in the ingredients list stay exactly as written in the pantry list above"
            f" (do not translate them to {language}); inside the steps, call them by their usual {language} name."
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
1. Generate {count} distinct, practical, delicious recipes{_variant_clause(variant)} that MAXIMIZE the use of ingredients expiring soonest (especially items expiring today, tomorrow, or in the next 3 days).
2. Keep the ingredient names simple, lowercase, and matching the pantry names whenever used (e.g., use exact names like '{pantry_items[0].ingredient.name}'), using compatible units (g, ml, pcs, tbsp, tsp) so the frontend can match quantities accurately.
3. If a recipe needs 1 or 2 common missing ingredients (like salt, olive oil, garlic, or a missing vegetable) to make the dish complete, include them in the ingredients list as well.
   The ingredients list must be COMPLETE: every food mentioned in the steps (including wraps, flatbread, tortillas, bread, sauces and toppings) must be in the list with a quantity. Never mention in the steps something that is not in the list.
{language_clause.strip()}{avoid_clause}{diet_clause}{category_clause}{time_clause}
"""

    # Models that exist for this API key (Dec 2026). gemini-2.5-* are retired for new users
    # and the 3.6/3.7 flash-lite names don't exist (404), so they are left out.
    FALLBACK_MODELS = [
        "gemini-3.5-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-flash-latest",
        "gemini-3.5-flash",
        "gemini-3.6-flash",
        "gemini-3.7-flash",
    ]

    # IMPORTANT: timeout în HttpOptions este în MILISECUNDE (60000 ms = 60 secunde).
    # 6 recipes as JSON can take 20-30 s, longer in Romanian: with 15 s every model hit 504 DEADLINE_EXCEEDED.
    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(api_version="v1beta", timeout=60_000),
    )

    parsed: GeneratedRecipesListSchema | None = None
    last_error: Exception | None = None
    dead_models: set[str] = set()  # modele care nu există (404): nu le mai încercăm
    no_thinking_setting: set[str] = set()  # models that refused the thinking setting (400)
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS

    for model_name in itertools.cycle(FALLBACK_MODELS):  # parcurge lista la nesfârșit
        if time.monotonic() >= deadline or len(dead_models) == len(FALLBACK_MODELS):
            break
        if model_name in dead_models:
            continue
        try:
            logger.info("Trying Gemini model: %s", model_name)
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=GeneratedRecipesListSchema,
                    temperature=0.4,
                    thinking_config=None if model_name in no_thinking_setting else _thinking_config(model_name),
                ),
            )
            parsed = GeneratedRecipesListSchema.model_validate_json(response.text)
            logger.info("Successfully generated recipes using model: %s", model_name)
            break
        except errors.APIError as e:
            last_error = e
            if e.code == 404:
                dead_models.add(model_name)
            elif e.code == 400 and model_name not in no_thinking_setting and _thinking_config(model_name):
                # This model doesn't accept the thinking setting: try it again without
                no_thinking_setting.add(model_name)
            elif e.code in NON_RETRYABLE_CODES:
                logger.error("Gemini error %s will not go away by retrying: %s", e.code, e)
                break
            logger.warning("Model %s failed (%s), trying next...", model_name, e)
        except Exception as e:  # JSON invalid, timeout etc.
            last_error = e
            logger.warning("Model %s failed (%s), trying next...", model_name, e)
        time.sleep(1)  # pauză scurtă între încercări

        if parsed is not None or time.monotonic() >= deadline:
            break
        time.sleep(2)  # pauză scurtă; modelele aglomerate își revin de multe ori în câteva secunde

    # No model answered in time (busy, quota, timeout): a clear 503 instead of a crash
    if parsed is None:
        logger.error("No Gemini model could generate recipes. Last error: %s", last_error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gemini could not generate recipes right now. Please try again in a minute.",
        )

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
            language=lang if lang in RECIPE_LANGUAGES else "en",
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