"""calls campaign_lead_id set null on delete

Revision ID: 16972fddaa7d
Revises: b1767cdc7dc5
Create Date: 2026-08-18 00:16:05.142938

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '16972fddaa7d'
down_revision: Union[str, Sequence[str], None] = 'b1767cdc7dc5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # The initial migration created this FK without ON DELETE SET NULL,
    # which meant a campaign lead couldn't be deleted while any call still
    # referenced it — even though calls.campaign_lead_id is nullable and
    # meant to survive its lead being removed.
    op.drop_constraint('fk_calls_campaign_lead_id', 'calls', type_='foreignkey')
    op.create_foreign_key(
        'fk_calls_campaign_lead_id', 'calls', 'outbound_campaign_leads', ['campaign_lead_id'], ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_calls_campaign_lead_id', 'calls', type_='foreignkey')
    op.create_foreign_key(
        'fk_calls_campaign_lead_id', 'calls', 'outbound_campaign_leads', ['campaign_lead_id'], ['id'],
    )
