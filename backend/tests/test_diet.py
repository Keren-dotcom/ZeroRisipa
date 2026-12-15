"""Diet tags and diet filters for recipes (ZER-19) and Gemini respecting them (ZER-20)."""

import json
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import seed
from app.models import Ingredient, PantryItem, Recipe, RecipeIngredient, RecipePin, User
from app.services import gemini_recipes
from app.services.diet import Diet, diet_group, tags_for_categories
from tests.test_pantry import auth_headers

NO_FISH_TAG = ["vegetarian", "vegan", "lactose_free", "gluten_free"]  # vegan: fasting_fish needs fish


# ---------- tag computation ----------


@pytest.mark.parametrize(
    ("categories", "expected"),
    [
        (["vegetables", "gluten-free grains", "oils"], NO_FISH_TAG),  # only plants, no gluten; no fish
        (["vegetables", "grains", "oils"], ["vegetarian", "vegan", "lactose_free"]),  # wheat, oats...
        (["vegetables", "condiments"], ["vegetarian", "vegan", "lactose_free"]),  # soy sauce may contain wheat
        (["vegetables", "dairy"], ["vegetarian", "gluten_free"]),
        (["vegetables", "eggs"], ["vegetarian", "lactose_free", "gluten_free"]),
        (["fruit", "honey"], ["vegetarian", "lactose_free", "gluten_free"]),  # honey: not vegan
        (["vegetables", "fish"], ["fasting_fish", "lactose_free", "gluten_free"]),
        (["vegetables", "Seafood "], ["fasting_fish", "lactose_free", "gluten_free"]),  # case/spaces ignored
        (["vegetables", "fish", "dairy"], ["gluten_free"]),
        (["vegetables", "meat"], ["lactose_free", "gluten_free"]),
        (["meat", "dairy", "grains"], []),
        (["vegetables", None], []),  # unknown category: no tags, to be safe
        (["vegetables", "ai-suggested"], []),
        ([], []),
    ],
)
def test_tags_for_categories(categories, expected) -> None:
    assert tags_for_categories(categories) == expected


def test_every_seed_ingredient_has_a_diet_group() -> None:
    unknown = [i["name"] for i in seed._load("ingredients.json") if diet_group(i.get("category")) is None]
    assert unknown == []


# ---------- API ----------


def _tags_by_name(items: list[dict]) -> dict[str, list[str]]:
    return {r["name"]: r["diet_tags"] for r in items}


def test_seed_recipes_get_tags(client: TestClient, db_session: Session) -> None:
    seed.run(db_session)
    tags = _tags_by_name(client.get("/recipes", params={"limit": 100}).json()["items"])
    assert tags["Bean stew"] == NO_FISH_TAG
    assert tags["Tuna pasta salad"] == ["fasting_fish", "lactose_free"]
    assert tags["Baked apples with honey"] == ["vegetarian", "lactose_free"]  # oats: not gluten-free
    assert tags["Pancakes"] == ["vegetarian"]
    assert tags["Chicken breast with rice"] == ["lactose_free", "gluten_free"]
    assert tags["Greek salad"] == ["vegetarian", "gluten_free"]

    detail = client.get(f"/recipes/{db_session.scalar(select(Recipe.id).where(Recipe.name == 'Bean stew'))}")
    assert detail.json()["diet_tags"] == NO_FISH_TAG


def test_list_filtered_by_diet(client: TestClient, db_session: Session) -> None:
    seed.run(db_session)

    vegan = client.get("/recipes", params={"diet": "vegan", "limit": 100}).json()
    assert vegan["total"] == len(vegan["items"]) > 0
    assert all("vegan" in r["diet_tags"] for r in vegan["items"])
    assert "Bean stew" in _tags_by_name(vegan["items"])

    fish = _tags_by_name(client.get("/recipes", params={"diet": "fasting_fish", "limit": 100}).json()["items"])
    assert "Tuna pasta salad" in fish and "Bean stew" not in fish  # fasting_fish needs fish
    assert all("fasting_fish" in t for t in fish.values())

    assert not set(fish) & set(_tags_by_name(vegan["items"]))

    # Several diets: the recipe must fit all of them
    both = client.get(
        "/recipes", params=[("diet", "vegetarian"), ("diet", "vegan"), ("limit", "100")]
    ).json()["items"]
    assert {r["name"] for r in both} == {r["name"] for r in vegan["items"]}
    assert client.get(
        "/recipes", params=[("diet", "vegetarian"), ("diet", "fasting_fish")]
    ).json()["items"] == []  # vegetarian means no fish

    lactose_free = _tags_by_name(client.get("/recipes", params={"diet": "lactose_free", "limit": 100}).json()["items"])
    assert "Chicken breast with rice" in lactose_free and "Pancakes" not in lactose_free
    gluten_free = _tags_by_name(client.get("/recipes", params={"diet": "gluten_free", "limit": 100}).json()["items"])
    assert "Chicken breast with rice" in gluten_free and "Greek salad" in gluten_free
    assert "Pasta with tomato sauce" not in gluten_free and "Pancakes" not in gluten_free

    assert client.get("/recipes", params={"diet": "keto"}).status_code == 422
    assert client.get("/recipes", params={"diet": "fasting"}).status_code == 422  # same as vegan, removed


def test_unknown_custom_ingredient_removes_tags(client: TestClient, db_session: Session) -> None:
    user = User(email="diet@example.com", hashed_password="x")
    db_session.add(user)
    db_session.flush()
    tomato = Ingredient(name="diet test tomato", category="vegetables", default_unit="g")
    mystery = Ingredient(name="mystery sauce", category=None, default_unit="g", owner_id=user.id)
    db_session.add_all([tomato, mystery])
    db_session.flush()

    def recipe(name: str, ingredients: list[Ingredient]) -> Recipe:
        r = Recipe(name=name, instructions="-", servings=1, prep_time_minutes=1)
        r.ingredients = [RecipeIngredient(ingredient=i, quantity=Decimal("1"), unit="g") for i in ingredients]
        return r

    db_session.add_all([recipe("Diet plain", [tomato]), recipe("Diet mystery", [tomato, mystery])])
    db_session.flush()

    tags = _tags_by_name(client.get("/recipes", params={"q": "Diet ", "limit": 100}).json()["items"])
    assert tags == {"Diet plain": NO_FISH_TAG, "Diet mystery": []}
    vegan = client.get("/recipes", params={"q": "Diet ", "diet": "vegan"}).json()["items"]
    assert [r["name"] for r in vegan] == ["Diet plain"]


def test_current_recipes_filtered_by_diet(client: TestClient, db_session: Session) -> None:
    seed.run(db_session)
    headers = auth_headers(client, "diet-current@example.com")
    user_id = db_session.scalar(select(User.id).where(User.email == "diet-current@example.com"))
    for name in ["Bean stew", "Pancakes", "Tuna pasta salad"]:
        db_session.add(RecipePin(user_id=user_id, recipe_id=db_session.scalar(select(Recipe.id).where(Recipe.name == name))))
    db_session.flush()

    every = client.get("/recipes/current", headers=headers).json()["items"]
    assert {r["name"] for r in every} == {"Bean stew", "Pancakes", "Tuna pasta salad"}
    assert {r["name"]: r["diet_tags"] for r in every}["Pancakes"] == ["vegetarian"]

    vegan = client.get("/recipes/current", params={"diet": "vegan"}, headers=headers).json()["items"]
    assert [r["name"] for r in vegan] == ["Bean stew"]
    fish = client.get("/recipes/current", params={"diet": "fasting_fish"}, headers=headers).json()["items"]
    assert {r["name"] for r in fish} == {"Tuna pasta salad"}
    assert client.get("/recipes/current", params={"diet": "x"}, headers=headers).status_code == 422


# ---------- Gemini (ZER-20), with a fake Gemini client ----------


class FakeGemini:
    """Stands in for genai.Client: remembers the prompt and returns a fixed answer."""

    def __init__(self, answer: dict) -> None:
        self.prompts: list[str] = []
        self.models = SimpleNamespace(generate_content=self._generate)
        self._answer = answer

    def _generate(self, model, contents, config):
        self.prompts.append(contents)
        return SimpleNamespace(text=json.dumps(self._answer))


def _generated(name: str, ingredients: list[tuple[str, str]]) -> dict:
    return {
        "name": name,
        "description": "Test recipe.",
        "servings": 2,
        "prep_time_minutes": 5,
        "cook_time_minutes": 5,
        "ingredients": [{"name": n, "quantity": 100, "unit": "g", "category": c} for n, c in ingredients],
        "steps": ["Cook."],
    }


@pytest.fixture
def fake_gemini(monkeypatch):
    def install(answer: dict) -> FakeGemini:
        fake = FakeGemini(answer)
        monkeypatch.setattr(gemini_recipes, "get_settings", lambda: SimpleNamespace(gemini_api_key="test"))
        monkeypatch.setattr(gemini_recipes.genai, "Client", lambda **kwargs: fake)
        return fake

    return install


def _pantry_user(db: Session) -> User:
    user = User(email="gemini-diet@example.com", hashed_password="x")
    db.add(user)
    db.flush()
    soon = date.today() + timedelta(days=2)
    for name, category in [("gd zucchini", "vegetables"), ("gd cream", "dairy"), ("gd leftovers", None)]:
        ing = Ingredient(name=name, category=category, default_unit="g", owner_id=user.id)
        db.add(ing)
        db.flush()
        db.add(PantryItem(user_id=user.id, ingredient_id=ing.id, quantity=Decimal("200"), unit="g", expiry_date=soon))
    db.flush()
    return user


def test_gemini_respects_diet(db_session: Session, fake_gemini) -> None:
    user = _pantry_user(db_session)
    fake = fake_gemini(
        {
            "recipes": [
                _generated("GD vegan stew", [("gd zucchini", "vegetables"), ("gd red lentils", "legumes")]),
                _generated("GD creamy zucchini", [("gd zucchini", "vegetables"), ("gd cream", "dairy")]),
                _generated("GD leftover bowl", [("gd zucchini", "vegetables"), ("gd leftovers", "grains")]),
                _generated("GD odd one", [("gd zucchini", "vegetables"), ("gd mystery", "something else")]),
            ]
        }
    )

    created = gemini_recipes.generate_zero_waste_recipes(db_session, user, [Diet.vegan])

    # The prompt has the rule and leaves out the pantry item the diet doesn't allow
    prompt = fake.prompts[0]
    assert "vegan: no meat, fish, seafood, dairy, eggs or honey" in prompt
    assert "gd zucchini" in prompt and "gd leftovers" in prompt
    assert "gd cream" not in prompt

    # Only recipes that pass the backend check are kept
    assert sorted(r.name for r in created) == ["GD leftover bowl", "GD vegan stew"]
    lentils = db_session.scalar(select(Ingredient).where(Ingredient.name == "gd red lentils"))
    assert lentils.category == "legumes" and lentils.owner_id == user.id
    # The user's ingredient with no category takes Gemini's category
    leftovers = db_session.scalar(select(Ingredient).where(Ingredient.name == "gd leftovers"))
    assert leftovers.category == "grains"
    # An unknown category from Gemini is not stored as is
    mystery = db_session.scalar(select(Ingredient).where(Ingredient.name == "gd mystery"))
    assert mystery.category == "ai-suggested"

    db_session.expire_all()
    for recipe in created:
        assert "vegan" in db_session.get(Recipe, recipe.id).diet_tags


def test_gemini_without_diet_keeps_everything(db_session: Session, fake_gemini) -> None:
    user = _pantry_user(db_session)
    fake = fake_gemini(
        {
            "recipes": [
                _generated("GD2 creamy zucchini", [("gd zucchini", "vegetables"), ("gd cream", "dairy")]),
                _generated("GD2 odd one", [("gd zucchini", "vegetables"), ("gd2 mystery", "")]),
            ]
        }
    )
    created = gemini_recipes.generate_zero_waste_recipes(db_session, user)
    assert sorted(r.name for r in created) == ["GD2 creamy zucchini", "GD2 odd one"]
    assert "gd cream" in fake.prompts[0]
    assert "DIET" not in fake.prompts[0]

    db_session.expire_all()
    unknown_recipe = db_session.scalar(select(Recipe).where(Recipe.name == "GD2 odd one"))
    assert unknown_recipe.diet_tags == []


def test_gemini_writes_in_the_chosen_language(db_session: Session, fake_gemini) -> None:
    user = _pantry_user(db_session)
    fake = fake_gemini({"recipes": [_generated("GD supă de dovlecei", [("gd zucchini", "vegetables")])]})

    created = gemini_recipes.generate_zero_waste_recipes(db_session, user, lang="ro")

    prompt = fake.prompts[0]
    assert "instructions in Romanian" in prompt
    # Ingredient names stay as in the pantry, so they still match
    assert "do not translate them to Romanian" in prompt
    # Every food used in the steps must be listed (e.g. the flatbread of a wrap)
    assert "The ingredients list must be COMPLETE" in prompt
    assert [r.name for r in created] == ["GD supă de dovlecei"]
    assert created[0].language == "ro"


def test_gemini_writes_in_english_by_default(db_session: Session, fake_gemini) -> None:
    user = _pantry_user(db_session)
    fake = fake_gemini({"recipes": [_generated("GD zucchini soup", [("gd zucchini", "vegetables")])]})

    gemini_recipes.generate_zero_waste_recipes(db_session, user)

    assert "instructions in English" in fake.prompts[0]
    assert "do not translate" not in fake.prompts[0]


def test_gemini_failure_is_a_clear_503(db_session: Session, monkeypatch) -> None:
    user = _pantry_user(db_session)

    class BrokenGemini:
        models = SimpleNamespace(generate_content=lambda **kwargs: (_ for _ in ()).throw(TimeoutError("too slow")))

    monkeypatch.setattr(gemini_recipes, "get_settings", lambda: SimpleNamespace(gemini_api_key="test"))
    monkeypatch.setattr(gemini_recipes.genai, "Client", lambda **kwargs: BrokenGemini())
    monkeypatch.setattr(gemini_recipes, "TOTAL_BUDGET_SECONDS", 0.5)
    monkeypatch.setattr(gemini_recipes.time, "sleep", lambda s: None)

    with pytest.raises(HTTPException) as exc:
        gemini_recipes.generate_zero_waste_recipes(db_session, user)
    assert exc.value.status_code == 503


def test_gemini_3_models_think_minimally() -> None:
    config = gemini_recipes._thinking_config("gemini-3.5-flash")
    assert config.thinking_level == gemini_recipes.types.ThinkingLevel.MINIMAL
    assert gemini_recipes._thinking_config("gemini-flash-latest") is None


def test_gemini_count_and_variant_in_prompt(db_session: Session, fake_gemini) -> None:
    user = _pantry_user(db_session)
    fake = fake_gemini({"recipes": [_generated("GD zucchini soup", [("gd zucchini", "vegetables")])]})

    gemini_recipes.generate_zero_waste_recipes(db_session, user, count=2, variant=1)

    assert "Generate 2 distinct" in fake.prompts[0]
    assert "(only soups, salads, bowls or other light meals)" in fake.prompts[0]

