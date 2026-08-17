import hmac
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sse_starlette.sse import EventSourceResponse
from sqlalchemy import delete as sql_delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.agent.prompt import build_system_prompt, split_precall_context
from backend.core.config import BACKEND_API_KEY
from backend.core.security import get_tenant
from backend.db.models import Call, Tenant
from backend.db.repo import create_pending_call, get_call_by_id
from backend.db.session import get_db
from backend.services.pubsub import call_channel, sse_stream
from backend.services.redis_client import get_redis
from backend.services.summary import format_transcript

router = APIRouter(tags=["calls"])


def _insights_payload(call, tenant: Tenant) -> dict:
    return {
        "call_id": str(call.id),
        "tenant_id": str(call.tenant_id),
        "phone_number": call.phone_number,
        "started_at": call.started_at.isoformat() if call.started_at else None,
        "ended_at": call.ended_at.isoformat() if call.ended_at else None,
        "created_at": call.created_at.isoformat() if call.created_at else None,
        "transcript": format_transcript(call.transcript or []),
        "outcome": call.outcome,
        "telco_status": call.telco_status,
        "telco_code": call.telco_code,
        "call_duration_secs": call.call_duration_secs,
        "ai_summary": call.ai_summary,
        "summary_pending": call.ended_at is not None and call.ai_summary is None,
        "lead_context": call.lead_context,
    }


@router.post("/calls/context")
async def create_call_context(
    request: Request,
    tenant: Tenant = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    payload = await request.json()
    persona_fields, lead_fields = split_precall_context(payload)

    if persona_fields:
        tenant.persona = {**tenant.persona, **persona_fields}
        db.add(tenant)
        await db.commit()
        await db.refresh(tenant)

    call = await create_pending_call(
        db,
        tenant,
        session_kind="browser_webrtc",
        phone_number=lead_fields.get("phone_number"),
        lead_context=lead_fields,
    )
    return {"call_id": str(call.id)}


@router.post("/calls/prompt-preview")
async def prompt_preview(request: Request, tenant: Tenant = Depends(get_tenant)):
    payload = await request.json()
    persona_fields, lead_fields = split_precall_context(payload)
    merged_persona = {**tenant.persona, **persona_fields}
    prompt = build_system_prompt(merged_persona, lead_fields)
    return {"prompt": prompt, "lead_context": lead_fields, "client_config": merged_persona}


@router.get("/calls")
async def list_calls(
    limit: int = 30,
    tenant: Tenant = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Call).where(Call.tenant_id == tenant.id).order_by(Call.created_at.desc()).limit(limit)
    )
    calls = result.scalars().all()
    return [
        {
            "call_id": str(c.id),
            "tenant_id": str(c.tenant_id),
            "phone_number": c.phone_number,
            "lead_context": c.lead_context,
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "ended_at": c.ended_at.isoformat() if c.ended_at else None,
            "outcome": c.outcome,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in calls
    ]


@router.get("/calls/{call_id}/insights")
async def get_call_insights(call_id: str, tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)):
    call = await get_call_by_id(db, call_id)
    if call is None or call.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    return _insights_payload(call, tenant)


@router.delete("/calls/{call_id}")
async def delete_call(call_id: str, tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)):
    try:
        call_uuid = uuid.UUID(call_id)
    except ValueError:
        return {"status": "not_found"}

    await db.execute(sql_delete(Call).where(Call.id == call_uuid, Call.tenant_id == tenant.id))
    await db.commit()
    return {"status": "deleted"}


@router.get("/calls/{call_id}/events")
async def call_events(
    call_id: str,
    tenant_id: str | None = None,
    api_key: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    # EventSource can't set custom headers, so auth arrives as query params
    # here instead of X-API-Key/X-Tenant-ID — everything else stays scoped
    # to the same require_api_key() check other endpoints use.
    if not BACKEND_API_KEY or not hmac.compare_digest(api_key or "", BACKEND_API_KEY):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    call = await get_call_by_id(db, call_id)
    initial_event = None
    if call is not None:
        tenant = await db.get(Tenant, call.tenant_id)
        if tenant is not None:
            if call.ai_summary is not None:
                initial_event = {"type": "SUMMARY_READY", "call_id": call_id, "insights": _insights_payload(call, tenant)}
            elif call.ended_at is not None:
                initial_event = {"type": "CALL_DISCONNECTED", "call_id": call_id, "ended_at": call.ended_at.isoformat()}

    redis = get_redis()
    return EventSourceResponse(sse_stream(redis, call_channel(call_id), initial_event))
