from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models import Recipe, RecipeFavorite, User
from app.schemas.history import FavoriteRead

router = APIRouter(tags=["favorites"])


@router.get("/favorites", response_model=list[FavoriteRead])
def list_favorites(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[RecipeFavorite]:
    """The user's favorite recipes, most recently added first."""
    return list(
        db.scalars(
            select(RecipeFavorite)
            .where(RecipeFavorite.user_id == user.id)
            .options(joinedload(RecipeFavorite.recipe))
            .order_by(RecipeFavorite.favorited_at.desc(), RecipeFavorite.recipe_id.desc())
        ).all()
    )


@router.put("/recipes/{recipe_id}/favorite", status_code=status.HTTP_204_NO_CONTENT)
def add_favorite(
    recipe_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> None:
    """Add a recipe to favorites. Adding it twice does nothing."""
    if db.get(Recipe, recipe_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
    if db.get(RecipeFavorite, (user.id, recipe_id)) is None:
        db.add(RecipeFavorite(user_id=user.id, recipe_id=recipe_id))
        db.commit()


@router.delete("/recipes/{recipe_id}/favorite", status_code=status.HTTP_204_NO_CONTENT)
def remove_favorite(
    recipe_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> None:
    """Remove a recipe from favorites. Does nothing if it was not a favorite."""
    db.execute(
        delete(RecipeFavorite).where(
            RecipeFavorite.user_id == user.id, RecipeFavorite.recipe_id == recipe_id
        )
    )
    db.commit()
