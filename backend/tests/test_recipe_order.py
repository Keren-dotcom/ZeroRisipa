"""Generated recipes are shown most urgent first: the ones using the soonest-expiring pantry items."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ingredient, PantryItem, Recipe, RecipeIngredient, RecipePin, RecipeSuggestion, User
from app.services.urgency import ingredient_weight
from tests.test_pantry import auth_headers


def _ingredient(db: Session, name: str, owner_id: int | None = None) -> Ingredient:
    ing = Ingredient(name=name, category="vegetables", default_unit="g", owner_id=owner_id)
    db.add(ing)
    db.flush()
    return ing


def _recipe(db: Session, name: str, ingredients: list[Ingredient]) -> Recipe:
    recipe = Recipe(name=name, instructions="Cook.", servings=2, prep_time_minutes=5, cook_time_minutes=5)
    db.add(recipe)
    db.flush()
    for ing in ingredients:
        db.add(RecipeIngredient(recipe_id=recipe.id, ingredient_id=ing.id, quantity=Decimal("1"), unit="g"))
    db.flush()
    return recipe


def test_ingredient_weight() -> None:
    assert ingredient_weight(0) == 1.0
    assert ingredient_weight(1) == 0.5
    assert ingredient_weight(-1) == 0.0  # expired food gives no credit
    assert ingredient_weight(1) > ingredient_weight(3) > ingredient_weight(30)


def test_current_recipes_most_urgent_first(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "order@example.com")
    user_id = db_session.scalar(select(User.id).where(User.email == "order@example.com"))
    today = date.today()

    spinach = _ingredient(db_session, "ro spinach")
    egg = _ingredient(db_session, "ro egg")
    pepper = _ingredient(db_session, "ro bell pepper")
    tuna = _ingredient(db_session, "ro tuna")
    pork = _ingredient(db_session, "ro minced pork")
    flour = _ingredient(db_session, "ro flour")
    # The pantry holds the user's own copy of bell pepper; recipes use the shared one: matched by name
    my_pepper = _ingredient(db_session, "RO Bell Pepper", owner_id=user_id)
    stale = _ingredient(db_session, "ro old milk")

    for ing, days in [(spinach, 1), (egg, 1), (my_pepper, 1), (tuna, 60), (pork, 4), (flour, 200), (stale, -2)]:
        db_session.add(
            PantryItem(user_id=user_id, ingredient_id=ing.id, quantity=Decimal("1"), unit="g",
                       expiry_date=today + timedelta(days=days))
        )

    # Created in the "wrong" order, the way Gemini may answer
    tuna_pasta = _recipe(db_session, "RO tuna pepper pasta", [tuna, pepper])
    flatbread = _recipe(db_session, "RO pork flatbread", [pork, flour])
    milk_soup = _recipe(db_session, "RO old milk soup", [stale, flour])
    frittata = _recipe(db_session, "RO spinach pepper frittata", [spinach, egg, pepper])
    pinned = _recipe(db_session, "RO pinned flour cake", [flour])

    now = datetime.now(timezone.utc)
    for recipe in [tuna_pasta, flatbread, milk_soup, frittata]:
        db_session.add(RecipeSuggestion(user_id=user_id, recipe_id=recipe.id, generated_at=now))
    db_session.add(RecipePin(user_id=user_id, recipe_id=pinned.id))
    db_session.flush()

    names = [r["name"] for r in client.get("/recipes/current", headers=headers).json()["items"]]
    assert names == [
        "RO pinned flour cake",  # pins always stay on top
        "RO spinach pepper frittata",  # 3 items expiring tomorrow
        "RO tuna pepper pasta",  # 1 tomorrow + tuna in 60 days
        "RO pork flatbread",  # pork in 4 days
        "RO old milk soup",  # expired milk counts for nothing
    ]
