"""Shared, tenant-scoped query helpers used by multiple routers/services."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import Call, Tenant


async def create_pending_call(
    db: AsyncSession,
    tenant: Tenant,
    session_kind: str,
    phone_number: str | None,
    lead_context: dict | None,
    campaign_lead_id: str | None = None,
) -> Call:
    """Insert a `calls` row before any transport connects.

    This is the mechanism that lets webhook-driven paths (Vobiz's `/answer`
    and `/ws`, which carry no `X-Tenant-ID` header) recover `tenant_id` and
    `lead_context` later by looking up this row by `call_id` alone.
    """
    call = Call(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        campaign_lead_id=uuid.UUID(campaign_lead_id) if campaign_lead_id else None,
        session_kind=session_kind,
        phone_number=phone_number,
        lead_context=lead_context,
    )
    db.add(call)
    await db.commit()
    await db.refresh(call)
    return call


async def get_call_by_id(db: AsyncSession, call_id: str) -> Call | None:
    try:
        call_uuid = uuid.UUID(call_id)
    except ValueError:
        return None
    return await db.scalar(select(Call).where(Call.id == call_uuid))


async def get_tenant_by_id(db: AsyncSession, tenant_id) -> Tenant | None:
    return await db.scalar(select(Tenant).where(Tenant.id == tenant_id))
