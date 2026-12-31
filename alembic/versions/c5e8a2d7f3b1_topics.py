"""thématiques modifiables par l'admin

Revision ID: c5e8a2d7f3b1
Revises: b2d6f8a1c4e7
Create Date: 2026-12-30 23:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c5e8a2d7f3b1'
down_revision: Union[str, None] = 'b2d6f8a1c4e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Les six thèmes du formulaire CFP du site, avec les mêmes valeurs.
TOPICS = [
    ('python-fondamentaux', 'Python fondamental et bonnes pratiques', 'Core Python and best practices'),
    ('web', 'Développement web', 'Web development'),
    ('data-science', 'Data science et analyse de données', 'Data science and analytics'),
    ('ia-ml', 'Intelligence artificielle et machine learning', 'Artificial intelligence and machine learning'),
    ('devops-cloud', 'DevOps, cloud et infrastructure', 'DevOps, cloud and infrastructure'),
    ('cybersecurite', 'Cybersécurité', 'Cybersecurity'),
]


def upgrade() -> None:
    topics = op.create_table(
        'topics',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('slug', sa.String(length=120), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('name_en', sa.String(length=100), nullable=True),
    )
    op.create_index(op.f('ix_topics_slug'), 'topics', ['slug'], unique=True)
    op.bulk_insert(topics, [{'slug': slug, 'name': name, 'name_en': name_en} for slug, name, name_en in TOPICS])


def downgrade() -> None:
    op.drop_table('topics')
