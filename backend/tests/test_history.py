from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Recipe, RecipeSuggestion, User
from tests.test_pantry import auth_headers


def make_recipe(db: Session, name: str, servings: int = 2) -> int:
    recipe = Recipe(name=name, instructions="Cook it.", servings=servings, prep_time_minutes=5)
    db.add(recipe)
    db.flush()
    return recipe.id


def test_favorites_add_list_remove(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    soup = make_recipe(db_session, "Test soup")
    salad = make_recipe(db_session, "Test salad")

    assert client.get("/favorites", headers=headers).json() == []
    assert client.put(f"/recipes/{soup}/favorite", headers=headers).status_code == 204
    assert client.put(f"/recipes/{salad}/favorite", headers=headers).status_code == 204
    # Adding twice does nothing
    assert client.put(f"/recipes/{soup}/favorite", headers=headers).status_code == 204

    names = {f["recipe"]["name"] for f in client.get("/favorites", headers=headers).json()}
    assert names == {"Test soup", "Test salad"}

    assert client.delete(f"/recipes/{soup}/favorite", headers=headers).status_code == 204
    assert client.delete(f"/recipes/{soup}/favorite", headers=headers).status_code == 204
    favorites = client.get("/favorites", headers=headers).json()
    assert [f["recipe"]["name"] for f in favorites] == ["Test salad"]
    assert "favorited_at" in favorites[0]


def test_favorites_are_per_user(client: TestClient, db_session: Session) -> None:
    ana = auth_headers(client, "ana@example.com")
    bob = auth_headers(client, "bob@example.com")
    soup = make_recipe(db_session, "Test soup")
    client.put(f"/recipes/{soup}/favorite", headers=ana)
    assert client.get("/favorites", headers=bob).json() == []


def test_favorite_errors(client: TestClient) -> None:
    headers = auth_headers(client, "ana@example.com")
    assert client.put("/recipes/999999/favorite", headers=headers).status_code == 404
    assert client.get("/favorites").status_code == 401


def test_current_recipes_show_favorite_flag(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    soup = make_recipe(db_session, "Test soup")
    salad = make_recipe(db_session, "Test salad")
    user = db_session.query(User).filter_by(email="ana@example.com").one()
    db_session.add_all(
        [RecipeSuggestion(user_id=user.id, recipe_id=soup), RecipeSuggestion(user_id=user.id, recipe_id=salad)]
    )
    db_session.flush()
    client.put(f"/recipes/{soup}/favorite", headers=headers)

    items = client.get("/recipes/current", headers=headers).json()["items"]
    flags = {i["name"]: i["is_favorite"] for i in items}
    assert flags == {"Test soup": True, "Test salad": False}


def test_cooking_history(client: TestClient, db_session: Session) -> None:
    headers = auth_headers(client, "ana@example.com")
    soup = make_recipe(db_session, "Test soup", servings=4)
    salad = make_recipe(db_session, "Test salad")

    first = client.post("/cooking-history", json={"recipe_id": soup}, headers=headers)
    assert first.status_code == 201
    assert first.json()["servings"] == 4  # defaults to the recipe's servings
    assert first.json()["recipe"]["name"] == "Test soup"

    second = client.post("/cooking-history", json={"recipe_id": salad, "servings": 1}, headers=headers)
    assert second.json()["servings"] == 1
    # The same recipe can be cooked many times
    client.post("/cooking-history", json={"recipe_id": soup}, headers=headers)

    history = client.get("/cooking-history", headers=headers).json()
    assert len(history) == 3
    assert history[0]["cooked_at"] >= history[-1]["cooked_at"]

    entry_id = second.json()["id"]
    assert client.delete(f"/cooking-history/{entry_id}", headers=headers).status_code == 204
    assert len(client.get("/cooking-history", headers=headers).json()) == 2


def test_cooking_history_errors_and_isolation(client: TestClient, db_session: Session) -> None:
    ana = auth_headers(client, "ana@example.com")
    bob = auth_headers(client, "bob@example.com")
    soup = make_recipe(db_session, "Test soup")

    assert client.post("/cooking-history", json={"recipe_id": 999999}, headers=ana).status_code == 404
    assert client.post("/cooking-history", json={"recipe_id": soup, "servings": 0}, headers=ana).status_code == 422
    entry = client.post("/cooking-history", json={"recipe_id": soup}, headers=ana).json()

    assert client.get("/cooking-history", headers=bob).json() == []
    assert client.delete(f"/cooking-history/{entry['id']}", headers=bob).status_code == 404
    assert client.get("/cooking-history").status_code == 401
