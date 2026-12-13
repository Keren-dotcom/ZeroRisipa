from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import seed
from app.models import (
    CustomFilter,
    Ingredient,
    Recipe,
    RecipeIngredient,
    RecipePin,
    User,
)
from app.routers import recipes as recipes_router
from tests.test_pantry import auth_headers


def test_custom_filter_crud_and_ownership(
    client: TestClient, db_session: Session
) -> None:
    assert client.get("/filters").status_code == 401
    assert client.post("/filters", json={"name": "No dairy"}).status_code == 401

    ingredient = Ingredient(name="filter peanuts", category="nuts", default_unit="g")
    db_session.add(ingredient)
    db_session.flush()
    ana = auth_headers(client, "filter-ana@example.com")
    ion = auth_headers(client, "filter-ion@example.com")

    created = client.post(
        "/filters",
        json={
            "name": "No dairy",
            "excluded_categories": [" Dairy ", "dairy"],
            "excluded_ingredient_ids": [ingredient.id, ingredient.id],
        },
        headers=ana,
    )
    assert created.status_code == 201
    custom_filter = created.json()
    assert custom_filter["name"] == "No dairy"
    assert custom_filter["excluded_categories"] == ["dairy"]
    assert custom_filter["excluded_ingredient_ids"] == [ingredient.id]

    assert client.get("/filters", headers=ana).json() == [custom_filter]
    assert client.get("/filters", headers=ion).json() == []
    assert (
        client.patch(
            f"/filters/{custom_filter['id']}", json={"name": "Changed"}, headers=ion
        ).status_code
        == 404
    )
    assert client.delete(f"/filters/{custom_filter['id']}", headers=ion).status_code == 404

    same_name_for_other_user = client.post(
        "/filters", json={"name": "No dairy"}, headers=ion
    )
    assert same_name_for_other_user.status_code == 201
    duplicate = client.post("/filters", json={"name": "No dairy"}, headers=ana)
    assert duplicate.status_code == 409
    other_filter = client.post("/filters", json={"name": "No peanuts"}, headers=ana)
    assert other_filter.status_code == 201
    duplicate_update = client.patch(
        f"/filters/{custom_filter['id']}",
        json={"name": "No peanuts"},
        headers=ana,
    )
    assert duplicate_update.status_code == 409

    updated = client.patch(
        f"/filters/{custom_filter['id']}",
        json={"name": "No lactose", "excluded_categories": []},
        headers=ana,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "No lactose"
    assert updated.json()["excluded_categories"] == []
    assert updated.json()["excluded_ingredient_ids"] == [ingredient.id]
    assert client.patch(f"/filters/{custom_filter['id']}", json={}, headers=ana).status_code == 422
    assert client.delete(f"/filters/{custom_filter['id']}", headers=ana).status_code == 204


def test_custom_filters_apply_to_recipe_endpoints(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    seed.run(db_session)
    user_headers = auth_headers(client, "filter-recipes@example.com")
    other_headers = auth_headers(client, "filter-other@example.com")
    user_id = db_session.scalar(
        select(User.id).where(User.email == "filter-recipes@example.com")
    )
    peanut = Ingredient(name="recipe filter peanuts", category="nuts", default_unit="g")
    db_session.add(peanut)
    db_session.flush()
    peanut_recipe = Recipe(
        name="Recipe filter peanut test",
        instructions="Mix.",
        servings=1,
        prep_time_minutes=1,
    )
    peanut_recipe.ingredients = [
        RecipeIngredient(
            ingredient=peanut, quantity=Decimal("10"), unit="g"
        )
    ]
    db_session.add(peanut_recipe)
    db_session.flush()

    category_filter = CustomFilter(
        user_id=user_id,
        name="No dairy",
        excluded_categories=["dairy"],
        excluded_ingredient_ids=[],
    )
    ingredient_filter = CustomFilter(
        user_id=user_id,
        name="No peanuts",
        excluded_categories=[],
        excluded_ingredient_ids=[peanut.id],
    )
    db_session.add_all([category_filter, ingredient_filter])
    db_session.flush()
    db_session.add_all(
        [
            RecipePin(user_id=user_id, recipe_id=peanut_recipe.id),
            RecipePin(
                user_id=user_id,
                recipe_id=db_session.scalar(
                    select(Recipe.id).where(Recipe.name == "Pancakes")
                ),
            ),
            RecipePin(
                user_id=user_id,
                recipe_id=db_session.scalar(
                    select(Recipe.id).where(Recipe.name == "Bean stew")
                ),
            ),
        ]
    )
    db_session.flush()

    filter_params = [
        ("filter_id", str(category_filter.id)),
        ("filter_id", str(ingredient_filter.id)),
        ("limit", "100"),
    ]
    assert client.get("/recipes", params=filter_params).status_code == 401
    assert (
        client.get("/recipes", params=filter_params, headers=other_headers).status_code
        == 404
    )
    recipes = client.get("/recipes", params=filter_params, headers=user_headers).json()
    recipe_names = {recipe["name"] for recipe in recipes["items"]}
    assert "Pancakes" not in recipe_names
    assert peanut_recipe.name not in recipe_names
    assert "Bean stew" in recipe_names

    vegan = client.get(
        "/recipes",
        params=filter_params + [("diet", "vegan")],
        headers=user_headers,
    ).json()["items"]
    assert vegan
    assert all("vegan" in recipe["diet_tags"] for recipe in vegan)
    assert all(recipe["name"] not in {"Pancakes", peanut_recipe.name} for recipe in vegan)

    current_params = filter_params[:2]
    current = client.get(
        "/recipes/current", params=current_params, headers=user_headers
    ).json()["items"]
    assert {recipe["name"] for recipe in current} == {"Bean stew"}

    monkeypatch.setattr(recipes_router, "pick_recipes", lambda *args: [])
    generated = client.post(
        "/recipes/generate", params=current_params, headers=user_headers
    )
    assert generated.status_code == 200
    assert {recipe["name"] for recipe in generated.json()["items"]} == {"Bean stew"}
