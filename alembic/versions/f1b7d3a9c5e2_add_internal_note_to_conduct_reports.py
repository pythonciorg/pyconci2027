"""add internal note to conduct reports

Revision ID: f1b7d3a9c5e2
Revises: e5a9c3d7f2b1
Create Date: 2026-10-23 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1b7d3a9c5e2'
down_revision: Union[str, None] = 'e5a9c3d7f2b1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('conduct_reports', sa.Column('internal_note', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('conduct_reports', 'internal_note')
