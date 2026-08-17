import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

CAMPAIGN_LEAD_STATUSES = (
    "queued",
    "dialing",
    "in_progress",
    "summarizing",
    "completed",
    "no_answer",
    "failed",
    "cancelled",
    "interrupted",
)

CAMPAIGN_STATUSES = ("draft", "running", "paused", "completed", "cancelled")


class Base(DeclarativeBase):
    pass


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = _uuid_pk()
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    persona: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    calls: Mapped[list["Call"]] = relationship(back_populates="tenant")
    campaigns: Mapped[list["Campaign"]] = relationship(back_populates="tenant")
    kb_documents: Mapped[list["KBDocument"]] = relationship(back_populates="tenant")


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False
    )
    campaign_lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("outbound_campaign_leads.id", name="fk_calls_campaign_lead_id", ondelete="SET NULL"),
        nullable=True,
    )
    session_kind: Mapped[str] = mapped_column(String, nullable=False)  # 'vobiz' | 'browser_webrtc'
    vobiz_call_uuid: Mapped[str | None] = mapped_column(String, nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String, nullable=True)
    lead_context: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    transcript: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    ai_summary: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String, nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String, nullable=True)
    telco_status: Mapped[str | None] = mapped_column(String, nullable=True)
    telco_code: Mapped[str | None] = mapped_column(String, nullable=True)
    call_duration_secs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tenant: Mapped["Tenant"] = relationship(back_populates="calls")

    __table_args__ = (
        Index("ix_calls_tenant_phone_started", "tenant_id", "phone_number", "started_at"),
        Index("ix_calls_tenant_created", "tenant_id", "created_at"),
    )


class Campaign(Base):
    # Named distinctly from a pre-existing "campaigns" table that already
    # holds live data in the shared RDS instance this app connects to — this
    # app's schema is additive, it never touches or renames prior tables.
    __tablename__ = "outbound_campaigns"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    bot_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String, nullable=False, default="draft")
    concurrency_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    total_leads: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dialed_leads: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    connected_leads: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_leads: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    meeting_booked_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="campaigns")
    leads: Mapped[list["CampaignLead"]] = relationship(
        back_populates="campaign",
        foreign_keys="CampaignLead.campaign_id",
        order_by="CampaignLead.scheduled_order",
    )

    __table_args__ = (
        CheckConstraint(f"status IN {CAMPAIGN_STATUSES}", name="ck_outbound_campaigns_status"),
        Index("ix_outbound_campaigns_tenant_created", "tenant_id", "created_at"),
    )


class CampaignLead(Base):
    __tablename__ = "outbound_campaign_leads"

    id: Mapped[uuid.UUID] = _uuid_pk()
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outbound_campaigns.id"), nullable=False
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False
    )
    scheduled_order: Mapped[int] = mapped_column(Integer, nullable=False)
    lead_name: Mapped[str] = mapped_column(String, nullable=False)
    phone_number: Mapped[str] = mapped_column(String, nullable=False)
    company_name: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str | None] = mapped_column(String, nullable=True)
    email: Mapped[str | None] = mapped_column(String, nullable=True)
    industry: Mapped[str | None] = mapped_column(String, nullable=True)
    use_case: Mapped[str | None] = mapped_column(String, nullable=True)
    custom_notes: Mapped[str | None] = mapped_column(String, nullable=True)
    engagement_action: Mapped[str | None] = mapped_column(String, nullable=True)
    call_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calls.id"), nullable=True
    )
    call_uuid: Mapped[str | None] = mapped_column(String, nullable=True)
    call_status: Mapped[str] = mapped_column(String, nullable=False, default="queued")
    outcome: Mapped[str | None] = mapped_column(String, nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String, nullable=True)
    call_duration_secs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    campaign: Mapped["Campaign"] = relationship(back_populates="leads", foreign_keys=[campaign_id])

    __table_args__ = (
        CheckConstraint(f"call_status IN {CAMPAIGN_LEAD_STATUSES}", name="ck_outbound_campaign_leads_status"),
        Index(
            "ix_outbound_campaign_leads_campaign_status_order",
            "campaign_id",
            "call_status",
            "scheduled_order",
        ),
    )


class KBDocument(Base):
    __tablename__ = "kb_documents"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String, nullable=False)
    s3_key: Mapped[str] = mapped_column(String, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String, nullable=False)
    last_modified: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    bedrock_kb_status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    bedrock_kb_job_id: Mapped[str | None] = mapped_column(String, nullable=True)
    faiss_status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tenant: Mapped["Tenant"] = relationship(back_populates="kb_documents")

    __table_args__ = (UniqueConstraint("tenant_id", "filename", name="uq_kb_documents_tenant_filename"),)
