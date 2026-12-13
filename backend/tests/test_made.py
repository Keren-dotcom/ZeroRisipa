"""POST /recipes/{id}/made (ZER-17): deduct a cooked recipe from the pantry."""

from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import CookedRecipe, Recipe, RecipeIngredient
from app.services.units import density, to_base
from tests.test_pantry import auth_headers, create_ingredient


def make_recipe(db: Session, ingredients: list[tuple[int, str, str]], servings: int = 2) -> int:
    """ingredients: (ingredient_id, quantity, unit)"""
    recipe = Recipe(name="Made test recipe", instructions="Cook it.", servings=servings, prep_time_minutes=5)
    recipe.ingredients = [
        RecipeIngredient(ingredient_id=i, quantity=Decimal(q), unit=u) for i, q, u in ingredients
    ]
    db.add(recipe)
    db.flush()
    return recipe.id


def add(client, headers, ingredient_id, quantity: str, unit: str, days: int) -> int:
    response = client.post(
        "/pantry",
        json={
            "ingredient_id": ingredient_id,
            "quantity": quantity,
            "unit": unit,
            "expiry_date": (date.today() + timedelta(days=days)).isoformat(),
        },
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()["id"]


def pantry(client, headers) -> dict[int, tuple[float, str]]:
    return {i["id"]: (float(i["quantity"]), i["unit"]) for i in client.get("/pantry", headers=headers).json()}


def made(client, headers, recipe_id, **kwargs):
    return client.post(f"/recipes/{recipe_id}/made", headers=headers, **kwargs)


def test_to_base() -> None:
    assert to_base(Decimal("1.5"), "kg") == (Decimal("1500.0"), "g")
    assert to_base(Decimal("2"), " L ") == (Decimal("2000"), "ml")
    assert to_base(Decimal("3"), "pcs") == (Decimal("3"), "pcs")
    assert to_base(Decimal("2"), "tbsp") == (Decimal("30"), "ml")
    assert to_base(Decimal("1"), "Teaspoons") == (Decimal("5"), "ml")


def test_density_matches_whole_words() -> None:
    assert density("salt") == Decimal("1.2")
    assert density("Sea Salt") == Decimal("1.2")
    assert density("olive oil") == Decimal("0.92")
    assert density("sour cream") == Decimal("1.0")
    assert density("unknown thing") == Decimal(1)


def test_full_deduction(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    flour = create_ingredient(client, headers, "Made flour")
    milk = create_ingredient(client, headers, "Made milk")
    flour_item = add(client, headers, flour, "500", "g", 5)
    milk_item = add(client, headers, milk, "200", "ml", 2)
    recipe = make_recipe(db_session, [(flour, "200", "g"), (milk, "200", "ml")])

    response = made(client, headers, recipe)
    assert response.status_code == 200
    body = response.json()
    assert body["skipped"] == []
    assert {(d["ingredient"], float(d["quantity"]), d["unit"]) for d in body["deducted"]} == {
        ("made flour", 200, "g"),
        ("made milk", 200, "ml"),
    }
    # Milk reached 0 and was deleted
    assert pantry(client, headers) == {flour_item: (300.0, "g")}
    assert {i["id"] for i in body["pantry"]} == {flour_item}
    assert milk_item not in pantry(client, headers)

    # Recorded in the cooking history
    history = client.get("/cooking-history", headers=headers).json()
    assert [h["id"] for h in history] == [body["history_id"]]
    assert history[0]["servings"] == 2


def test_partial_and_missing(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    eggs = create_ingredient(client, headers, "Made eggs")
    cheese = create_ingredient(client, headers, "Made cheese")
    add(client, headers, eggs, "1", "pcs", 3)
    recipe = make_recipe(db_session, [(eggs, "3", "pcs"), (cheese, "100", "g")])

    body = made(client, headers, recipe).json()
    assert [(d["ingredient"], float(d["quantity"])) for d in body["deducted"]] == [("made eggs", 1)]
    skipped = {s["ingredient"]: (s["reason"], float(s["short"]), s["unit"]) for s in body["skipped"]}
    assert skipped == {"made eggs": ("not_enough", 2, "pcs"), "made cheese": ("missing", 100, "g")}
    assert body["pantry"] == []


def test_kg_to_g_and_l_to_ml(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    rice = create_ingredient(client, headers, "Made rice")
    sugar = create_ingredient(client, headers, "Made sugar")
    water = create_ingredient(client, headers, "Made water")
    rice_item = add(client, headers, rice, "1", "kg", 10)
    sugar_item = add(client, headers, sugar, "1", "kg", 10)
    water_item = add(client, headers, water, "500", "ml", 10)
    recipe = make_recipe(
        db_session, [(rice, "300", "g"), (sugar, "5", "g"), (water, "0.2", "l")]
    )

    body = made(client, headers, recipe).json()
    assert body["skipped"] == []
    assert pantry(client, headers) == {
        rice_item: (0.7, "kg"),
        sugar_item: (995.0, "g"),  # 0.995 kg doesn't fit 2 decimals, so it's stored in grams
        water_item: (300.0, "ml"),
    }


def test_fifo_by_expiry(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    milk = create_ingredient(client, headers, "Made milk")
    later = add(client, headers, milk, "1", "l", 7)
    sooner = add(client, headers, milk, "300", "ml", 1)
    middle = add(client, headers, milk, "400", "ml", 3)
    recipe = make_recipe(db_session, [(milk, "500", "ml")])

    made(client, headers, recipe)
    # 300 ml from the item expiring first (deleted), then 200 ml from the next one
    assert pantry(client, headers) == {middle: (200.0, "ml"), later: (1.0, "l")}
    assert sooner not in pantry(client, headers)


def test_unit_mismatch(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    garlic = create_ingredient(client, headers, "Made garlic")
    item = add(client, headers, garlic, "3", "pcs", 4)
    recipe = make_recipe(db_session, [(garlic, "10", "g")])

    body = made(client, headers, recipe).json()
    assert body["deducted"] == []
    assert body["skipped"][0]["reason"] == "unit_mismatch"
    assert pantry(client, headers) == {item: (3.0, "pcs")}


def test_servings_scale_quantities(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    pasta = create_ingredient(client, headers, "Made pasta")
    item = add(client, headers, pasta, "1000", "g", 4)
    recipe = make_recipe(db_session, [(pasta, "200", "g")], servings=2)

    body = made(client, headers, recipe, json={"servings": 5}).json()
    assert body["servings"] == 5
    assert float(body["deducted"][0]["quantity"]) == 500
    assert pantry(client, headers) == {item: (500.0, "g")}
    assert made(client, headers, recipe, json={"servings": 0}).status_code == 422


def test_dry_run_saves_nothing(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    oil = create_ingredient(client, headers, "Made oil")
    item = add(client, headers, oil, "100", "ml", 4)
    recipe = make_recipe(db_session, [(oil, "100", "ml")])

    body = made(client, headers, recipe, params={"dry_run": "true"}).json()
    assert body["dry_run"] is True
    assert body["history_id"] is None
    assert float(body["deducted"][0]["quantity"]) == 100
    assert pantry(client, headers) == {item: (100.0, "ml")}
    assert db_session.query(CookedRecipe).count() == 0


def test_other_users_pantry_untouched(client: TestClient, db_session: Session) -> None:
    ana = auth_headers(client, "ana@example.com")
    bob = auth_headers(client, "bob@example.com")
    # A shared-looking name, but each user has their own private ingredient and pantry
    ana_salt = create_ingredient(client, ana, "Made salt")
    bob_salt = create_ingredient(client, bob, "Made salt")
    bob_item = add(client, bob, bob_salt, "50", "g", 1)
    recipe = make_recipe(db_session, [(ana_salt, "10", "g"), (bob_salt, "10", "g")])

    body = made(client, ana, recipe).json()
    assert {s["reason"] for s in body["skipped"]} == {"missing"}
    assert pantry(client, bob) == {bob_item: (50.0, "g")}
    assert client.get("/cooking-history", headers=bob).json() == []


def test_errors(client: TestClient) -> None:
    headers = auth_headers(client, "ana@example.com")
    assert made(client, headers, 999999).status_code == 404
    assert client.post("/recipes/1/made").status_code == 401


def test_expired_items_are_not_used(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    milk = create_ingredient(client, headers, "Made milk")
    eggs = create_ingredient(client, headers, "Made eggs")
    old_milk = add(client, headers, milk, "1000", "ml", -3)
    fresh_milk = add(client, headers, milk, "300", "ml", 2)
    old_eggs = add(client, headers, eggs, "6", "pcs", -1)
    recipe = make_recipe(db_session, [(milk, "200", "ml"), (eggs, "2", "pcs")])

    body = made(client, headers, recipe).json()
    # Milk comes from the fresh item even though the expired one "expires first"
    assert [(d["ingredient"], float(d["quantity"])) for d in body["deducted"]] == [("made milk", 200)]
    assert [(s["ingredient"], s["reason"], float(s["short"])) for s in body["skipped"]] == [
        ("made eggs", "expired", 2)
    ]
    assert pantry(client, headers) == {
        old_milk: (1000.0, "ml"),
        fresh_milk: (100.0, "ml"),
        old_eggs: (6.0, "pcs"),
    }


def test_item_expiring_today_is_still_used(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    bread = create_ingredient(client, headers, "Made bread")
    add(client, headers, bread, "2", "slice", 0)
    recipe = make_recipe(db_session, [(bread, "2", "slice")])

    body = made(client, headers, recipe).json()
    assert body["skipped"] == []
    assert body["pantry"] == []


def test_spoons_taken_from_grams_and_millilitres(client: TestClient, db_session: Session) -> None:
    # The bug from the demo: the recipe says 0.5 tsp salt, the pantry has salt in grams
    headers = auth_headers(client, "ana@example.com")
    salt = create_ingredient(client, headers, "Made salt")
    oil = create_ingredient(client, headers, "Made olive oil")
    flour = create_ingredient(client, headers, "Made flour")
    salt_item = add(client, headers, salt, "500", "g", 300)
    oil_item = add(client, headers, oil, "1", "l", 100)
    flour_item = add(client, headers, flour, "1", "kg", 60)
    recipe = make_recipe(
        db_session, [(salt, "0.5", "tsp"), (oil, "2", "tbsp"), (flour, "1", "cup")]
    )

    body = made(client, headers, recipe).json()
    assert body["skipped"] == []
    # Reported in the recipe's own units
    assert {(d["ingredient"], float(d["quantity"]), d["unit"]) for d in body["deducted"]} == {
        ("made salt", 0.5, "tsp"),
        ("made olive oil", 2, "tbsp"),
        ("made flour", 1, "cup"),
    }
    # 0.5 tsp = 2.5 ml * 1.2 g/ml = 3 g salt; 2 tbsp = 30 ml oil; 1 cup = 240 ml * 0.53 = 127.2 g flour
    assert pantry(client, headers) == {
        salt_item: (497.0, "g"),
        oil_item: (0.97, "l"),
        flour_item: (872.8, "g"),
    }


def test_grams_taken_from_millilitres(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    honey = create_ingredient(client, headers, "Made honey")
    item = add(client, headers, honey, "100", "ml", 30)
    recipe = make_recipe(db_session, [(honey, "142", "g")])  # 142 g / 1.42 g/ml = 100 ml

    body = made(client, headers, recipe).json()
    assert body["skipped"] == []
    assert [(float(d["quantity"]), d["unit"]) for d in body["deducted"]] == [(142, "g")]
    assert item not in pantry(client, headers)


def test_not_enough_reported_in_recipe_unit(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    salt = create_ingredient(client, headers, "Made salt")
    add(client, headers, salt, "3", "g", 30)  # = 0.5 tsp
    recipe = make_recipe(db_session, [(salt, "2", "tsp")])

    body = made(client, headers, recipe).json()
    assert [(float(d["quantity"]), d["unit"]) for d in body["deducted"]] == [(0.5, "tsp")]
    assert [(s["reason"], float(s["short"]), s["unit"]) for s in body["skipped"]] == [
        ("not_enough", 1.5, "tsp")
    ]
