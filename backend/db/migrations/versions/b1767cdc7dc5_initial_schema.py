"""initial schema

Revision ID: b1767cdc7dc5
Revises: 
Create Date: 2026-08-17 23:31:37.498794

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b1767cdc7dc5'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Hand-ordered (autogenerate's table order didn't respect the
    # calls <-> outbound_campaign_leads FK cycle): tenants and
    # outbound_campaigns first (no cross-refs to the cycle), then calls
    # without its campaign_lead_id FK, then outbound_campaign_leads (which
    # can reference calls.id and outbound_campaigns.id directly), then the
    # deferred calls.campaign_lead_id FK is added via ALTER TABLE.
    op.create_table('tenants',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('slug', sa.String(), nullable=False),
    sa.Column('display_name', sa.String(), nullable=False),
    sa.Column('persona', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('display_name')
    )
    op.create_index(op.f('ix_tenants_slug'), 'tenants', ['slug'], unique=True)
    op.create_table('kb_documents',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('filename', sa.String(), nullable=False),
    sa.Column('s3_key', sa.String(), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('content_hash', sa.String(), nullable=False),
    sa.Column('last_modified', sa.DateTime(timezone=True), nullable=False),
    sa.Column('bedrock_kb_status', sa.String(), nullable=False),
    sa.Column('bedrock_kb_job_id', sa.String(), nullable=True),
    sa.Column('faiss_status', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'filename', name='uq_kb_documents_tenant_filename')
    )
    op.create_table('outbound_campaigns',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('bot_config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('concurrency_limit', sa.Integer(), nullable=False),
    sa.Column('total_leads', sa.Integer(), nullable=False),
    sa.Column('dialed_leads', sa.Integer(), nullable=False),
    sa.Column('connected_leads', sa.Integer(), nullable=False),
    sa.Column('completed_leads', sa.Integer(), nullable=False),
    sa.Column('meeting_booked_count', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('draft', 'running', 'paused', 'completed', 'cancelled')", name='ck_outbound_campaigns_status'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_outbound_campaigns_tenant_created', 'outbound_campaigns', ['tenant_id', 'created_at'], unique=False)
    op.create_table('calls',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('campaign_lead_id', sa.UUID(), nullable=True),
    sa.Column('session_kind', sa.String(), nullable=False),
    sa.Column('vobiz_call_uuid', sa.String(), nullable=True),
    sa.Column('phone_number', sa.String(), nullable=True),
    sa.Column('lead_context', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('transcript', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('ai_summary', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('outcome', sa.String(), nullable=True),
    sa.Column('sentiment', sa.String(), nullable=True),
    sa.Column('telco_status', sa.String(), nullable=True),
    sa.Column('telco_code', sa.String(), nullable=True),
    sa.Column('call_duration_secs', sa.Integer(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_calls_tenant_created', 'calls', ['tenant_id', 'created_at'], unique=False)
    op.create_index('ix_calls_tenant_phone_started', 'calls', ['tenant_id', 'phone_number', 'started_at'], unique=False)
    op.create_table('outbound_campaign_leads',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('campaign_id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('scheduled_order', sa.Integer(), nullable=False),
    sa.Column('lead_name', sa.String(), nullable=False),
    sa.Column('phone_number', sa.String(), nullable=False),
    sa.Column('company_name', sa.String(), nullable=True),
    sa.Column('role', sa.String(), nullable=True),
    sa.Column('email', sa.String(), nullable=True),
    sa.Column('industry', sa.String(), nullable=True),
    sa.Column('use_case', sa.String(), nullable=True),
    sa.Column('custom_notes', sa.String(), nullable=True),
    sa.Column('engagement_action', sa.String(), nullable=True),
    sa.Column('call_id', sa.UUID(), nullable=True),
    sa.Column('call_uuid', sa.String(), nullable=True),
    sa.Column('call_status', sa.String(), nullable=False),
    sa.Column('outcome', sa.String(), nullable=True),
    sa.Column('sentiment', sa.String(), nullable=True),
    sa.Column('call_duration_secs', sa.Integer(), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("call_status IN ('queued', 'dialing', 'in_progress', 'summarizing', 'completed', 'no_answer', 'failed', 'cancelled', 'interrupted')", name='ck_outbound_campaign_leads_status'),
    sa.ForeignKeyConstraint(['call_id'], ['calls.id'], ),
    sa.ForeignKeyConstraint(['campaign_id'], ['outbound_campaigns.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_outbound_campaign_leads_campaign_status_order', 'outbound_campaign_leads', ['campaign_id', 'call_status', 'scheduled_order'], unique=False)
    op.create_foreign_key('fk_calls_campaign_lead_id', 'calls', 'outbound_campaign_leads', ['campaign_lead_id'], ['id'])
    # NOTE: autogenerate also proposed dropping the pre-existing 'campaign_leads',
    # 'call_summaries', 'pending_call_contexts', and 'campaigns' tables — those
    # belong to a prior/sibling deployment sharing this RDS instance and are left
    # untouched on purpose. This migration is purely additive.


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_calls_campaign_lead_id', 'calls', type_='foreignkey')
    op.drop_index('ix_outbound_campaign_leads_campaign_status_order', table_name='outbound_campaign_leads')
    op.drop_table('outbound_campaign_leads')
    op.drop_index('ix_calls_tenant_phone_started', table_name='calls')
    op.drop_index('ix_calls_tenant_created', table_name='calls')
    op.drop_table('calls')
    op.drop_index('ix_outbound_campaigns_tenant_created', table_name='outbound_campaigns')
    op.drop_table('outbound_campaigns')
    op.drop_table('kb_documents')
    op.drop_index(op.f('ix_tenants_slug'), table_name='tenants')
    op.drop_table('tenants')
