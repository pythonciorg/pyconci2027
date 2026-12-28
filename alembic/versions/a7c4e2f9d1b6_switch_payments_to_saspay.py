"""switch payments from GeniusPay to SasPay

Colonnes renommées sans nom de prestataire (les données sont conservées) et ajout de
l'identifiant de transaction. Les tentatives GeniusPay encore ouvertes sont annulées :
SasPay ne les connaît pas, leur statut ne pourrait plus jamais être lu.

Revision ID: a7c4e2f9d1b6
Revises: f1b7d3a9c5e2
Create Date: 2026-12-28 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7c4e2f9d1b6'
down_revision: Union[str, None] = 'f1b7d3a9c5e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('payments', 'geniuspay_id', new_column_name='provider_session_id')
    op.alter_column('payments', 'geniuspay_reference', new_column_name='reference')
    op.execute('ALTER INDEX ix_payments_geniuspay_id RENAME TO ix_payments_provider_session_id')
    op.execute('ALTER INDEX ix_payments_geniuspay_reference RENAME TO ix_payments_reference')
    op.add_column('payments', sa.Column('provider_transaction_id', sa.String(length=255), nullable=True))
    op.create_index(op.f('ix_payments_provider_transaction_id'), 'payments', ['provider_transaction_id'], unique=False)
    op.execute("UPDATE payments SET status = 'cancelled' WHERE status IN ('pending', 'processing')")


def downgrade() -> None:
    # Les tentatives annulées par upgrade() le restent.
    op.drop_index(op.f('ix_payments_provider_transaction_id'), table_name='payments')
    op.drop_column('payments', 'provider_transaction_id')
    op.execute('ALTER INDEX ix_payments_reference RENAME TO ix_payments_geniuspay_reference')
    op.execute('ALTER INDEX ix_payments_provider_session_id RENAME TO ix_payments_geniuspay_id')
    op.alter_column('payments', 'reference', new_column_name='geniuspay_reference')
    op.alter_column('payments', 'provider_session_id', new_column_name='geniuspay_id')
