"""espace speaker, courriers types et codes d'invitation

Revision ID: b2d6f8a1c4e7
Revises: a7c4e2f9d1b6
Create Date: 2026-12-30 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2d6f8a1c4e7'
down_revision: Union[str, None] = 'a7c4e2f9d1b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'email_templates',
        sa.Column('key', sa.String(length=50), primary_key=True),
        sa.Column('subject', sa.String(length=255), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        'promo_codes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('code', sa.String(length=40), nullable=False),
        sa.Column('label', sa.String(length=150), nullable=True),
        sa.Column('ticket_category_id', sa.Integer(), sa.ForeignKey('ticket_categories.id'), nullable=False),
        sa.Column('max_uses', sa.Integer(), nullable=False),
        sa.Column('speakers_only', sa.Boolean(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('expires_on', sa.Date(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(op.f('ix_promo_codes_code'), 'promo_codes', ['code'], unique=True)
    op.create_index(op.f('ix_promo_codes_ticket_category_id'), 'promo_codes', ['ticket_category_id'], unique=False)

    op.add_column('orders', sa.Column('promo_code_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_orders_promo_code_id', 'orders', 'promo_codes', ['promo_code_id'], ['id'])
    op.create_index(op.f('ix_orders_promo_code_id'), 'orders', ['promo_code_id'], unique=False)

    op.add_column('speakers', sa.Column('email', sa.String(length=255), nullable=True))
    # Les speakers déjà créés restent visibles sur le site.
    op.add_column('speakers', sa.Column('is_published', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column('speakers', sa.Column('access_token', sa.String(length=64), nullable=True))
    op.add_column('speakers', sa.Column('photo_file', sa.String(length=100), nullable=True))
    op.add_column('speakers', sa.Column('presentation_file', sa.String(length=100), nullable=True))
    op.add_column('speakers', sa.Column('presentation_name', sa.String(length=255), nullable=True))
    op.add_column('speakers', sa.Column('presentation_url', sa.String(length=500), nullable=True))
    op.add_column('speakers', sa.Column('info_emailed_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_speakers_access_token'), 'speakers', ['access_token'], unique=True)

    op.add_column('cfp_submissions', sa.Column('decision_emailed_status', sa.String(length=20), nullable=True))
    op.add_column('cfp_submissions', sa.Column('decision_emailed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('cfp_submissions', 'decision_emailed_at')
    op.drop_column('cfp_submissions', 'decision_emailed_status')
    op.drop_index(op.f('ix_speakers_access_token'), table_name='speakers')
    for column in (
        'info_emailed_at', 'presentation_url', 'presentation_name', 'presentation_file',
        'photo_file', 'access_token', 'is_published', 'email',
    ):
        op.drop_column('speakers', column)
    op.drop_index(op.f('ix_orders_promo_code_id'), table_name='orders')
    op.drop_constraint('fk_orders_promo_code_id', 'orders', type_='foreignkey')
    op.drop_column('orders', 'promo_code_id')
    op.drop_table('promo_codes')
    op.drop_table('email_templates')
