"""Fast "Generate recipes": saved recipes are shown instantly, Gemini recipes come in small parallel requests."""

from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PantryItem, Recipe, User
from app.routers import recipes as recipes_router
from tests.test_pantry import auth_headers
from tests.test_recipe_order import _ingredient, _recipe


def _names(response) -> list[str]:
    return [item["name"] for item in response.json()["items"]]


def test_suggest_saved_picks_urgent_recipes_in_the_language(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "fast@example.com")
    user_id = db_session.scalar(select(User.id).where(User.email == "fast@example.com"))
    today = date.today()
    spinach = _ingredient(db_session, "fs spinach")
    rice = _ingredient(db_session, "fs rice")
    other = _ingredient(db_session, "fs caviar")
    for ing, days in [(spinach, 0), (rice, 30)]:
        db_session.add(PantryItem(user_id=user_id, ingredient_id=ing.id, quantity=Decimal("1"), unit="g",
                                  expiry_date=today + timedelta(days=days)))

    urgent = _recipe(db_session, "FS spanac cu orez", [spinach, rice])
    later = _recipe(db_session, "FS orez simplu", [rice])
    english = _recipe(db_session, "FS spinach soup", [spinach])
    unrelated = _recipe(db_session, "FS icre", [other])
    for recipe in (urgent, later, unrelated):
        recipe.language = "ro"
    db_session.flush()

    response = client.post("/recipes/suggest-saved?lang=ro", headers=headers)
    assert response.status_code == 200
    names = _names(response)
    # Romanian only, uses the pantry, most urgent first; a recipe using nothing from the pantry is left out
    assert names[:2] == ["FS spanac cu orez", "FS orez simplu"]
    assert "FS spinach soup" not in names and "FS icre" not in names
    assert english.language == "en"

    # Asking again doesn't fail and doesn't duplicate them
    again = client.post("/recipes/suggest-saved?lang=ro", headers=headers)
    assert again.status_code == 200
    assert _names(again).count("FS spanac cu orez") == 1


def test_generate_passes_count_and_variant(client: TestClient, db_session: Session, monkeypatch) -> None:
    seen = {}
    fallback = _recipe(db_session, "FS fallback stew", [_ingredient(db_session, "fs beans")])

    def fake_pick(db, user, diets, max_minutes, lang, count, variant):
        seen.update(lang=lang, count=count, variant=variant)
        return [fallback]

    monkeypatch.setattr(recipes_router, "pick_recipes", fake_pick)
    headers = auth_headers(client, "fast2@example.com")

    # The same recipe twice (e.g. the empty-pantry fallback in parallel requests) must not fail
    for _ in range(2):
        response = client.post("/recipes/generate?lang=ro&count=2&variant=1", headers=headers)
        assert response.status_code == 200
    assert seen == {"lang": "ro", "count": 2, "variant": 1}
    assert _names(response) == ["FS fallback stew"]
    assert client.post("/recipes/generate?count=9", headers=headers).status_code == 422
