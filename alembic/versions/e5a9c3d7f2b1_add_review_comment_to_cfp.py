"""add review comment to cfp submissions

Revision ID: e5a9c3d7f2b1
Revises: d8e2b4c6a1f3
Create Date: 2026-10-22 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5a9c3d7f2b1'
down_revision: Union[str, None] = 'd8e2b4c6a1f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cfp_submissions', sa.Column('review_comment', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('cfp_submissions', 'review_comment')
