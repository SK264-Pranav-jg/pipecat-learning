import csv
import hmac
import io
import json
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sse_starlette.sse import EventSourceResponse
from sqlalchemy import delete as sql_delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import BACKEND_API_KEY
from backend.core.security import get_tenant
from backend.db.models import Campaign, CampaignLead, Tenant
from backend.db.session import get_db
from backend.services import campaign_scheduler
from backend.services.pubsub import campaign_channel, sse_stream
from backend.services.redis_client import get_redis

router = APIRouter(tags=["campaigns"])

# Column aliases accepted in the uploaded CSV, mirroring
# CampaignUploadModal.tsx's client-side preview parser so the same file that
# previews correctly in the browser also ingests correctly here.
_COLUMN_ALIASES = {
    "lead_name": ["leadname", "fullname", "name", "contactname"],
    "phone_number": ["phonenumber", "phone", "mobile", "mobilenumber", "contact"],
    "email": ["email", "emailaddress", "mail"],
    "company_name": ["companyname", "company", "organization"],
    "role": ["role", "jobtitle", "title", "designation"],
    "industry": ["industry", "sector", "vertical"],
    "engagement_action": ["engagementaction", "engagement", "action", "trigger"],
    "use_case": ["usecase", "notes", "customnotes", "description"],
}


def _normalize_header(h: str) -> str:
    return h.strip().strip("\"'").lower().replace(" ", "").replace("-", "").replace("_", "").replace(".", "")


def _parse_csv(content: bytes) -> list[dict]:
    text = content.decode("utf-8-sig", errors="ignore")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if len(rows) < 2:
        return []

    normalized_headers = [_normalize_header(h) for h in rows[0]]
    alias_lookup = {}
    for field, aliases in _COLUMN_ALIASES.items():
        for alias in aliases:
            alias_lookup[_normalize_header(alias)] = field

    leads = []
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        raw = dict(zip(normalized_headers, row))
        lead = {}
        for norm_header, value in raw.items():
            field = alias_lookup.get(norm_header)
            if field and value.strip():
                lead[field] = value.strip()
        if lead.get("phone_number"):
            leads.append(lead)
    return leads


@router.post("/campaigns/upload")
async def upload_campaign_csv(
    file: UploadFile = File(...),
    name: str = Form(...),
    tenant_id: str = Form("default"),
    bot_config: str = Form("{}"),
    tenant: Tenant = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    content = await file.read()
    leads = _parse_csv(content)
    if not leads:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No valid leads found in CSV")

    campaign = Campaign(
        tenant_id=tenant.id,
        name=name,
        bot_config=json.loads(bot_config) if bot_config else {},
        status="draft",
        total_leads=len(leads),
    )
    db.add(campaign)
    await db.flush()

    for idx, lead in enumerate(leads):
        db.add(
            CampaignLead(
                campaign_id=campaign.id,
                tenant_id=tenant.id,
                scheduled_order=idx,
                lead_name=lead.get("lead_name") or f"Lead #{idx + 1}",
                phone_number=lead["phone_number"],
                company_name=lead.get("company_name"),
                role=lead.get("role"),
                email=lead.get("email"),
                industry=lead.get("industry"),
                use_case=lead.get("use_case"),
                engagement_action=lead.get("engagement_action"),
            )
        )
    await db.commit()
    await db.refresh(campaign)

    return {
        "status": "ok",
        "campaign_id": str(campaign.id),
        "name": campaign.name,
        "total_leads": campaign.total_leads,
        "campaign": _serialize_campaign(campaign, leads=None),
    }


def _serialize_campaign(campaign: Campaign, leads: list[CampaignLead] | None, active_calls: list | None = None) -> dict:
    data = {
        "id": str(campaign.id),
        "tenant_id": str(campaign.tenant_id),
        "name": campaign.name,
        "bot_config": campaign.bot_config,
        "status": campaign.status,
        "total_leads": campaign.total_leads,
        "dialed_leads": campaign.dialed_leads,
        "connected_leads": campaign.connected_leads,
        "completed_leads": campaign.completed_leads,
        "meeting_booked_count": campaign.meeting_booked_count,
        "created_at": campaign.created_at.isoformat() if campaign.created_at else None,
        "started_at": campaign.started_at.isoformat() if campaign.started_at else None,
        "ended_at": campaign.ended_at.isoformat() if campaign.ended_at else None,
        "is_running": campaign.status == "running",
    }
    if leads is not None:
        data["leads"] = [_serialize_lead(l) for l in leads]
    if active_calls is not None:
        data["active_calls"] = active_calls
    return data


def _serialize_lead(lead: CampaignLead) -> dict:
    return {
        "id": str(lead.id),
        "campaign_id": str(lead.campaign_id),
        "tenant_id": str(lead.tenant_id),
        "scheduled_order": lead.scheduled_order,
        "lead_name": lead.lead_name,
        "phone_number": lead.phone_number,
        "company_name": lead.company_name,
        "role": lead.role,
        "email": lead.email,
        "industry": lead.industry,
        "use_case": lead.use_case,
        "custom_notes": lead.custom_notes,
        "engagement_action": lead.engagement_action,
        "call_id": str(lead.call_id) if lead.call_id else None,
        "call_uuid": lead.call_uuid,
        "call_status": lead.call_status,
        "outcome": lead.outcome,
        "sentiment": lead.sentiment,
        "call_duration_secs": lead.call_duration_secs,
        "attempts": lead.attempts,
        "created_at": lead.created_at.isoformat() if lead.created_at else None,
        "started_at": lead.started_at.isoformat() if lead.started_at else None,
        "ended_at": lead.ended_at.isoformat() if lead.ended_at else None,
    }


async def _active_calls_for_campaign(db: AsyncSession, campaign_id) -> list[dict]:
    result = await db.execute(
        select(CampaignLead).where(
            CampaignLead.campaign_id == campaign_id,
            CampaignLead.call_status.in_(("dialing", "in_progress")),
        )
    )
    leads = result.scalars().all()
    return [
        {
            "call_id": str(l.call_id) if l.call_id else str(l.id),
            "lead_id": str(l.id),
            "lead_name": l.lead_name,
            "company_name": l.company_name,
            "role": l.role,
            "phone_number": l.phone_number,
            "call_status": "in_progress" if l.call_status == "in_progress" else "dialing",
            "started_at": l.started_at.isoformat() if l.started_at else None,
            "call_uuid": l.call_uuid,
        }
        for l in leads
    ]


@router.get("/campaigns")
async def list_campaigns(tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Campaign).where(Campaign.tenant_id == tenant.id).order_by(Campaign.created_at.desc())
    )
    campaigns = result.scalars().all()
    return [_serialize_campaign(c, leads=None) for c in campaigns]


@router.get("/campaigns/{campaign_id}")
async def get_campaign(campaign_id: str, tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)):
    try:
        c_uuid = uuid.UUID(campaign_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid campaign ID")

    campaign = await db.get(Campaign, c_uuid)
    if campaign is None or campaign.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    result = await db.execute(
        select(CampaignLead)
        .where(CampaignLead.campaign_id == campaign.id)
        .order_by(CampaignLead.scheduled_order)
    )
    leads = result.scalars().all()
    active_calls = await _active_calls_for_campaign(db, campaign.id)
    return _serialize_campaign(campaign, leads=leads, active_calls=active_calls)


@router.post("/campaigns/{campaign_id}/start")
async def start_campaign_endpoint(
    campaign_id: str, concurrency: int = 3, tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)
):
    try:
        c_uuid = uuid.UUID(campaign_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid campaign ID")

    campaign = await db.get(Campaign, c_uuid)
    if campaign is None or campaign.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    await campaign_scheduler.start_campaign(campaign_id, concurrency)
    return {"status": "started"}


@router.post("/campaigns/{campaign_id}/pause")
async def pause_campaign_endpoint(campaign_id: str, tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)):
    try:
        c_uuid = uuid.UUID(campaign_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid campaign ID")

    campaign = await db.get(Campaign, c_uuid)
    if campaign is None or campaign.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    await campaign_scheduler.pause_campaign(campaign_id)
    return {"status": "paused"}


@router.post("/campaigns/{campaign_id}/resume")
async def resume_campaign_endpoint(
    campaign_id: str, concurrency: int = 3, tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)
):
    try:
        c_uuid = uuid.UUID(campaign_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid campaign ID")

    campaign = await db.get(Campaign, c_uuid)
    if campaign is None or campaign.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    await campaign_scheduler.resume_campaign(campaign_id, concurrency)
    return {"status": "running"}


@router.post("/campaigns/{campaign_id}/stop")
async def stop_campaign_endpoint(campaign_id: str, tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)):
    try:
        c_uuid = uuid.UUID(campaign_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid campaign ID")

    campaign = await db.get(Campaign, c_uuid)
    if campaign is None or campaign.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    await campaign_scheduler.stop_campaign(campaign_id)
    return {"status": "cancelled"}


@router.delete("/campaigns/{campaign_id}")
async def delete_campaign(campaign_id: str, tenant: Tenant = Depends(get_tenant), db: AsyncSession = Depends(get_db)):
    try:
        campaign_uuid = uuid.UUID(campaign_id)
    except ValueError:
        return {"status": "not_found"}

    await db.execute(sql_delete(CampaignLead).where(CampaignLead.campaign_id == campaign_uuid))
    await db.execute(sql_delete(Campaign).where(Campaign.id == campaign_uuid, Campaign.tenant_id == tenant.id))
    await db.commit()
    return {"status": "deleted"}


@router.get("/campaigns/{campaign_id}/export")
async def export_campaign_csv(campaign_id: str, tenant_id: str | None = None, api_key: str | None = None, db: AsyncSession = Depends(get_db)):
    if not BACKEND_API_KEY or not hmac.compare_digest(api_key or "", BACKEND_API_KEY):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    try:
        c_uuid = uuid.UUID(campaign_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid campaign ID")

    campaign = await db.get(Campaign, c_uuid)
    if campaign is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    result = await db.execute(
        select(CampaignLead).where(CampaignLead.campaign_id == campaign.id).order_by(CampaignLead.scheduled_order)
    )
    leads = result.scalars().all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["lead_name", "phone_number", "company_name", "role", "email", "call_status", "outcome", "sentiment", "call_duration_secs"]
    )
    for l in leads:
        writer.writerow(
            [l.lead_name, l.phone_number, l.company_name, l.role, l.email, l.call_status, l.outcome, l.sentiment, l.call_duration_secs]
        )
    buffer.seek(0)

    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{campaign.name}.csv"'},
    )


@router.get("/campaigns/{campaign_id}/events")
async def campaign_events(campaign_id: str, api_key: str | None = None, db: AsyncSession = Depends(get_db)):
    if not BACKEND_API_KEY or not hmac.compare_digest(api_key or "", BACKEND_API_KEY):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    try:
        c_uuid = uuid.UUID(campaign_id)
    except ValueError:
        c_uuid = None

    campaign = await db.get(Campaign, c_uuid) if c_uuid else None
    initial_event = None
    if campaign is not None:
        active_calls = await _active_calls_for_campaign(db, campaign.id)
        initial_event = {
            "type": "ACTIVE_CALLS_UPDATED",
            "campaign_id": campaign_id,
            "active_calls": active_calls,
        }

    redis = get_redis()
    return EventSourceResponse(sse_stream(redis, campaign_channel(campaign_id), initial_event))
