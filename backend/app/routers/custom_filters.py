from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models import CustomFilter, Ingredient, User
from app.schemas.custom_filter import (
    CustomFilterCreate,
    CustomFilterRead,
    CustomFilterUpdate,
)

router = APIRouter(prefix="/filters", tags=["filters"])


def _get_filter(db: Session, user_id: int, filter_id: int) -> CustomFilter:
    custom_filter = db.scalar(
        select(CustomFilter).where(
            CustomFilter.id == filter_id, CustomFilter.user_id == user_id
        )
    )
    if custom_filter is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Filter not found")
    return custom_filter


def _validate_ingredients(
    db: Session, user_id: int, ingredient_ids: list[int]
) -> None:
    if not ingredient_ids:
        return
    available_ids = set(
        db.scalars(
            select(Ingredient.id).where(
                Ingredient.id.in_(ingredient_ids), Ingredient.visible_to(user_id)
            )
        ).all()
    )
    if available_ids != set(ingredient_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="One or more ingredients are not available",
        )


def _raise_duplicate_name(
    db: Session, user_id: int, name: str, exclude_id: int | None = None
) -> None:
    stmt = select(CustomFilter.id).where(
        CustomFilter.user_id == user_id, CustomFilter.name == name
    )
    if exclude_id is not None:
        stmt = stmt.where(CustomFilter.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A filter with this name already exists",
        )


def _commit_filter(db: Session, custom_filter: CustomFilter) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        duplicate = select(CustomFilter.id).where(
            CustomFilter.user_id == custom_filter.user_id,
            CustomFilter.name == custom_filter.name,
        )
        if custom_filter.id is not None:
            duplicate = duplicate.where(CustomFilter.id != custom_filter.id)
        if db.scalar(duplicate) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A filter with this name already exists",
            )
        raise


@router.get("", response_model=list[CustomFilterRead])
def list_filters(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[CustomFilter]:
    return list(
        db.scalars(
            select(CustomFilter)
            .where(CustomFilter.user_id == user.id)
            .order_by(CustomFilter.name, CustomFilter.id)
        ).all()
    )


@router.post(
    "", response_model=CustomFilterRead, status_code=status.HTTP_201_CREATED
)
def create_filter(
    data: CustomFilterCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CustomFilter:
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Filter name cannot be blank")
    _raise_duplicate_name(db, user.id, name)
    _validate_ingredients(db, user.id, data.excluded_ingredient_ids)
    custom_filter = CustomFilter(
        user_id=user.id,
        name=name,
        excluded_categories=data.excluded_categories,
        excluded_ingredient_ids=data.excluded_ingredient_ids,
    )
    db.add(custom_filter)
    _commit_filter(db, custom_filter)
    db.refresh(custom_filter)
    return custom_filter


@router.patch("/{filter_id}", response_model=CustomFilterRead)
def update_filter(
    filter_id: int,
    data: CustomFilterUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CustomFilter:
    custom_filter = _get_filter(db, user.id, filter_id)
    updates = data.model_dump(exclude_unset=True)
    if not updates or any(value is None for value in updates.values()):
        raise HTTPException(status_code=422, detail="Provide at least one non-null field")

    if "name" in updates:
        name = updates["name"].strip()
        if not name:
            raise HTTPException(status_code=422, detail="Filter name cannot be blank")
        _raise_duplicate_name(db, user.id, name, exclude_id=filter_id)
        updates["name"] = name
    if "excluded_ingredient_ids" in updates:
        _validate_ingredients(db, user.id, updates["excluded_ingredient_ids"])

    for field, value in updates.items():
        setattr(custom_filter, field, value)
    _commit_filter(db, custom_filter)
    db.refresh(custom_filter)
    return custom_filter


@router.delete("/{filter_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_filter(
    filter_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    custom_filter = _get_filter(db, user.id, filter_id)
    db.delete(custom_filter)
    db.commit()
