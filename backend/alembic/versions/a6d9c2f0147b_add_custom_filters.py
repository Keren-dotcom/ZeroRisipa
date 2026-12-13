"""add custom filters

Revision ID: a6d9c2f0147b
Revises: 8dddac0fb160
Create Date: 2026-12-13

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a6d9c2f0147b"
down_revision: Union[str, None] = "8dddac0fb160"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "custom_filters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("excluded_categories", sa.JSON(), nullable=False),
        sa.Column("excluded_ingredient_ids", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_custom_filters_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_custom_filters")),
        sa.UniqueConstraint("user_id", "name", name="uq_custom_filters_user_name"),
    )
    op.create_index(
        op.f("ix_custom_filters_user_id"), "custom_filters", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_custom_filters_user_id"), table_name="custom_filters")
    op.drop_table("custom_filters")
