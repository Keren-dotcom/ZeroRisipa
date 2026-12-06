"""Filter recipes by total time, ?max_minutes= (ZER-26)."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import seed
from app.models import Recipe, RecipePin, User
from app.services import gemini_recipes
from app.services.diet import Diet
from tests.test_diet import _generated, _pantry_user, fake_gemini  # noqa: F401 (fixture)
from tests.test_pantry import auth_headers


def _total(recipe: dict) -> int:
    return recipe["prep_time_minutes"] + recipe["cook_time_minutes"]


def test_list_filtered_by_time(client: TestClient, db_session: Session) -> None:
    seed.run(db_session)
    every = client.get("/recipes", params={"limit": 100}).json()["items"]

    quick = client.get("/recipes", params={"max_minutes": 20, "limit": 100}).json()
    assert quick["total"] == len(quick["items"]) == sum(1 for r in every if _total(r) <= 20)
    assert 0 < quick["total"] < len(every)
    assert all(_total(r) <= 20 for r in quick["items"])
    assert "Greek salad" in {r["name"] for r in quick["items"]}  # 10 min

    # Combined with a diet: both must match
    both = client.get("/recipes", params={"max_minutes": 30, "diet": "vegan", "limit": 100}).json()["items"]
    assert both and all(_total(r) <= 30 and "vegan" in r["diet_tags"] for r in both)
    assert {r["name"] for r in both} == {r["name"] for r in every if _total(r) <= 30 and "vegan" in r["diet_tags"]}

    for bad in [0, 601, "abc"]:
        assert client.get("/recipes", params={"max_minutes": bad}).status_code == 422


def test_current_recipes_filtered_by_time(client: TestClient, db_session: Session) -> None:
    seed.run(db_session)
    headers = auth_headers(client, "time-current@example.com")
    user_id = db_session.scalar(select(User.id).where(User.email == "time-current@example.com"))
    for name in ["Greek salad", "Vegetable soup"]:  # 10 min and 50 min
        db_session.add(RecipePin(user_id=user_id, recipe_id=db_session.scalar(select(Recipe.id).where(Recipe.name == name))))
    db_session.flush()

    quick = client.get("/recipes/current", params={"max_minutes": 15}, headers=headers).json()["items"]
    assert [r["name"] for r in quick] == ["Greek salad"]
    every = client.get("/recipes/current", params={"max_minutes": 60}, headers=headers).json()["items"]
    assert {r["name"] for r in every} == {"Greek salad", "Vegetable soup"}


def test_gemini_respects_time_limit(db_session: Session, fake_gemini) -> None:  # noqa: F811
    user = _pantry_user(db_session)
    quick = _generated("GT quick", [("gd zucchini", "vegetables")])  # 5 + 5 = 10 min
    slow = _generated("GT slow", [("gd zucchini", "vegetables")])
    slow["cook_time_minutes"] = 40
    fake = fake_gemini({"recipes": [quick, slow]})

    created = gemini_recipes.generate_zero_waste_recipes(db_session, user, [Diet.vegan], max_minutes=15)

    assert "at most 15 minutes" in fake.prompts[0]
    assert [r.name for r in created] == ["GT quick"]
