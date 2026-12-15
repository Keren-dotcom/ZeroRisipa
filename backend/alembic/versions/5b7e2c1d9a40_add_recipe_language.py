"""add language to recipes

Revision ID: 5b7e2c1d9a40
Revises: 8dddac0fb160
Create Date: 2026-12-15 18:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5b7e2c1d9a40'
down_revision: Union[str, None] = '8dddac0fb160'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Language the recipe is written in ("en" / "ro"), so saved recipes can be offered
    # instantly in the app's language
    op.add_column('recipes', sa.Column('language', sa.String(length=2), server_default='en', nullable=False))
    op.create_index('ix_recipes_language', 'recipes', ['language'])
    # Recipes already generated in Romanian: their text has Romanian letters
    op.execute(
        "UPDATE recipes SET language = 'ro' "
        "WHERE name || ' ' || coalesce(description, '') || ' ' || instructions ~ '[ăâîșțşţĂÂÎȘȚŞŢ]'"
    )


def downgrade() -> None:
    op.drop_index('ix_recipes_language', table_name='recipes')
    op.drop_column('recipes', 'language')
