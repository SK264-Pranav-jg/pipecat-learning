"""Per-lead aggregated dashboard — derived from `calls` at query time.

No separate `leads` table: maintaining an aggregate table means every call
write must also transactionally upsert it, for a read that's cheap enough to
compute on demand at this volume (sales campaigns, not millions of
calls/day). Revisit only if this aggregation shows up in slow-query logs.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.security import get_tenant
from backend.db.models import Call, Tenant
from backend.db.session import get_db

router = APIRouter(tags=["leads"])


@router.get("/leads/{phone_number}/summary")
async def get_lead_summary(
    phone_number: str,
    tenant: Tenant = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Call)
        .where(Call.tenant_id == tenant.id, Call.phone_number == phone_number)
        .order_by(Call.started_at.desc().nullslast(), Call.created_at.desc())
    )
    calls = result.scalars().all()
    if not calls:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No calls found for this lead")

    latest = calls[0]
    total_talk_secs = sum(c.call_duration_secs or 0 for c in calls)

    key_highlights: list[str] = []
    for c in calls:
        if c.ai_summary and c.ai_summary.get("key_highlights"):
            key_highlights.extend(c.ai_summary["key_highlights"])
        if len(key_highlights) >= 6:
            break

    lead_context = next((c.lead_context for c in calls if c.lead_context), None)

    return {
        "phone_number": phone_number,
        "tenant_id": str(tenant.id),
        "lead_context": lead_context,
        "total_calls": len(calls),
        "total_talk_secs": total_talk_secs,
        "latest_outcome": latest.outcome,
        "latest_sentiment": latest.sentiment,
        "key_highlights": key_highlights[:6],
        "calls": [
            {
                "call_id": str(c.id),
                "tenant_id": str(c.tenant_id),
                "started_at": c.started_at.isoformat() if c.started_at else None,
                "ended_at": c.ended_at.isoformat() if c.ended_at else None,
                "outcome": c.outcome,
                "call_duration_secs": c.call_duration_secs,
                "ai_summary": c.ai_summary,
            }
            for c in calls
        ],
    }
