from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


class CustomFilter(TimestampMixin, Base):
    __tablename__ = "custom_filters"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_custom_filters_user_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    excluded_categories: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    excluded_ingredient_ids: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=list
    )

    user: Mapped["User"] = relationship(back_populates="custom_filters")
