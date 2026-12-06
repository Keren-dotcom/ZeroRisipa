from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models import CookedRecipe, Recipe, User
from app.schemas.history import CookedRecipeCreate, CookedRecipeRead

router = APIRouter(prefix="/cooking-history", tags=["cooking history"])


@router.get("", response_model=list[CookedRecipeRead])
def list_history(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[CookedRecipe]:
    """Recipes the user has cooked, newest first."""
    return list(
        db.scalars(
            select(CookedRecipe)
            .where(CookedRecipe.user_id == user.id)
            .options(joinedload(CookedRecipe.recipe))
            .order_by(CookedRecipe.cooked_at.desc(), CookedRecipe.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )


@router.post("", response_model=CookedRecipeRead, status_code=status.HTTP_201_CREATED)
def record_cooked(
    payload: CookedRecipeCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CookedRecipe:
    """Log that the user cooked a recipe. This only records history; it does not touch
    the pantry (that is the job of ZER-17's POST /recipes/{id}/made)."""
    recipe = db.get(Recipe, payload.recipe_id)
    if recipe is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
    entry = CookedRecipe(
        user_id=user.id, recipe_id=recipe.id, servings=payload.servings or recipe.servings
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(
    entry_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> None:
    """Remove an entry from the user's history (e.g. logged by mistake)."""
    entry = db.get(CookedRecipe, entry_id)
    if entry is None or entry.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History entry not found")
    db.delete(entry)
    db.commit()
