"""Redis-coordinated campaign dialer — one tick loop per app instance, no
leader election, cooperating purely through Redis + Postgres.

Coordination:
- `campaign:{id}:control` (Redis string: running|paused|stopped) is the fast
  flag flipped by /start /pause /resume /stop. Postgres `outbound_campaigns.status`
  is the durable copy — if Redis is missing the key (e.g. Redis restarted),
  the tick loop self-heals by reloading from Postgres.
- `active_campaigns` (Redis set) tracks which campaign ids any instance
  should be polling; added on start/resume, removed on pause/stop/complete.
- Every tick, for each active campaign, try to acquire a global call slot
  (shared with single "Call this number" clicks — see concurrency.py); if
  granted, claim the next queued lead via `FOR UPDATE SKIP LOCKED` so two
  app instances waking up in the same tick never dial the same lead twice.

`campaign_leads.call_status` state machine (values match
`frontend/src/api.ts` CampaignLead.call_status exactly):
queued -> dialing -> in_progress -> summarizing -> completed
Off-path: dialing->no_answer (dial timeout), */dialing/in_progress->failed
(REST/pipeline error, bounded via `attempts`), any non-terminal->cancelled
(campaign stopped), in_progress->interrupted (websocket dropped without a
clean on_pipeline_finished).
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

import aiohttp
from sqlalchemy import select, update

from backend.core.config import CALL_CONCURRENCY_MAX, get_public_url
from backend.db.models import Call, Campaign, CampaignLead
from backend.db.session import async_session_factory
from backend.services import vobiz_client
from backend.services.concurrency import active_slot_count, default_scope_resolver, release_call_slot
from backend.services.pubsub import campaign_channel, publish_event
from backend.services.redis_client import get_redis

logger = logging.getLogger("colca.campaign_scheduler")

_TICK_SECS = 2.0
_ACTIVE_CAMPAIGNS_KEY = "campaigns:active"
_MAX_ATTEMPTS = 3
_DIAL_TIMEOUT_SECS = 60.0


def _control_key(campaign_id: str) -> str:
    return f"campaign:{campaign_id}:control"


async def mark_campaign_active(campaign_id: str, control: str) -> None:
    redis = get_redis()
    await redis.set(_control_key(campaign_id), control)
    if control == "running":
        await redis.sadd(_ACTIVE_CAMPAIGNS_KEY, campaign_id)
    else:
        await redis.srem(_ACTIVE_CAMPAIGNS_KEY, campaign_id)


async def _get_control(redis, campaign_id: str) -> str:
    control = await redis.get(_control_key(campaign_id))
    if control:
        return control
    # Redis lost the key (e.g. restart) — reload from Postgres and re-seed.
    c_uuid = uuid.UUID(campaign_id) if isinstance(campaign_id, str) else campaign_id
    async with async_session_factory() as db:
        campaign = await db.get(Campaign, c_uuid)
        if campaign is None:
            return "stopped"
        control = "running" if campaign.status == "running" else campaign.status
        await redis.set(_control_key(campaign_id), control)
        if control == "running":
            await redis.sadd(_ACTIVE_CAMPAIGNS_KEY, campaign_id)
        return control


async def _claim_next_lead(db, campaign_id: str) -> CampaignLead | None:
    c_uuid = uuid.UUID(campaign_id) if isinstance(campaign_id, str) else campaign_id
    result = await db.execute(
        select(CampaignLead.id)
        .where(CampaignLead.campaign_id == c_uuid, CampaignLead.call_status == "queued")
        .order_by(CampaignLead.scheduled_order)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    lead_id = result.scalar_one_or_none()
    if lead_id is None:
        return None

    await db.execute(
        update(CampaignLead).where(CampaignLead.id == lead_id).values(
            call_status="dialing", started_at=datetime.now(timezone.utc)
        )
    )
    await db.commit()
    return await db.get(CampaignLead, lead_id)


async def _update_campaign_counters(db, campaign_id: str) -> dict:
    c_uuid = uuid.UUID(campaign_id) if isinstance(campaign_id, str) else campaign_id
    campaign = await db.get(Campaign, c_uuid)
    if campaign is None:
        return {}
    result = await db.execute(select(CampaignLead).where(CampaignLead.campaign_id == c_uuid))
    leads = result.scalars().all()

    campaign.dialed_leads = sum(1 for l in leads if l.call_status != "queued")
    campaign.connected_leads = sum(
        1 for l in leads if l.call_status in ("in_progress", "summarizing", "completed")
    )
    campaign.completed_leads = sum(1 for l in leads if l.call_status == "completed")
    campaign.meeting_booked_count = sum(1 for l in leads if l.outcome == "Meeting Booked")
    await db.commit()

    return {
        "total": campaign.total_leads,
        "dialed": campaign.dialed_leads,
        "connected": campaign.connected_leads,
        "completed": campaign.completed_leads,
        "meeting_booked": campaign.meeting_booked_count,
    }


async def _dial_lead(campaign_id: str, lead: CampaignLead, tenant_id: str) -> None:
    """Places the Vobiz call for a claimed lead. Runs fire-and-forget from
    the tick loop so a slow/failed dial doesn't block claiming other leads.
    """
    redis = get_redis()
    call_id = None
    tenant_uuid = uuid.UUID(str(tenant_id)) if tenant_id else lead.tenant_id
    try:
        async with aiohttp.ClientSession() as http_session:
            async with async_session_factory() as db:
                call = Call(
                    tenant_id=tenant_uuid,
                    campaign_lead_id=lead.id,
                    session_kind="vobiz",
                    phone_number=lead.phone_number,
                    lead_context={
                        "lead_name": lead.lead_name,
                        "company_name": lead.company_name,
                        "role": lead.role,
                        "email": lead.email,
                        "industry": lead.industry,
                        "use_case": lead.use_case,
                        "custom_notes": lead.custom_notes,
                        "engagement_action": lead.engagement_action,
                    },
                )
                db.add(call)
                await db.commit()
                await db.refresh(call)
                call_id = str(call.id)

                public_url = get_public_url()
                answer_url = f"{public_url}/answer?call_id={call_id}"
                hangup_url = f"{public_url}/vobiz/hangup-callback/{call_id}"

                result = await vobiz_client.place_call(
                    session=http_session,
                    redis=redis,
                    call_id=call_id,
                    tenant_id=str(tenant_uuid),
                    to_number=lead.phone_number,
                    answer_url=answer_url,
                    hangup_url=hangup_url,
                )
                call.vobiz_call_uuid = result.get("request_uuid") or result.get("call_uuid")

                lead_row = await db.get(CampaignLead, lead.id)
                if lead_row:
                    lead_row.call_id = call.id
                    lead_row.call_uuid = call.vobiz_call_uuid
                    lead_row.started_at = datetime.now(timezone.utc)
                    await db.commit()

        await publish_event(
            redis,
            campaign_channel(campaign_id),
            {
                "type": "LEAD_STATUS_CHANGED",
                "campaign_id": campaign_id,
                "lead_id": str(lead.id),
                "call_id": call_id,
                "call_status": "dialing",
                "lead_name": lead.lead_name,
                "phone_number": lead.phone_number,
            },
        )
    except vobiz_client.NoCallSlotAvailable:
        # Slot was taken between claim and dial — revert to queued, no attempt burned.
        async with async_session_factory() as db:
            await db.execute(
                update(CampaignLead).where(CampaignLead.id == lead.id).values(call_status="queued")
            )
            await db.commit()
    except Exception:
        logger.exception(f"[campaign_scheduler] Failed to dial lead_id={lead.id}")
        async with async_session_factory() as db:
            lead_row = await db.get(CampaignLead, lead.id)
            if lead_row:
                lead_row.attempts += 1
                lead_row.call_status = "queued" if lead_row.attempts < _MAX_ATTEMPTS else "failed"
                await db.commit()
                new_status = lead_row.call_status
            else:
                new_status = "failed"

        await publish_event(
            get_redis(),
            campaign_channel(campaign_id),
            {
                "type": "LEAD_STATUS_CHANGED",
                "campaign_id": campaign_id,
                "lead_id": str(lead.id),
                "call_status": new_status,
                "lead_name": lead.lead_name,
                "phone_number": lead.phone_number,
            },
        )


async def _tick_campaign(campaign_id: str) -> bool:
    """Returns False if the campaign has nothing left to do (all leads terminal)."""
    redis = get_redis()
    control = await _get_control(redis, campaign_id)
    if control != "running":
        return False

    c_uuid = uuid.UUID(campaign_id) if isinstance(campaign_id, str) else campaign_id

    async with async_session_factory() as db:
        campaign = await db.get(Campaign, c_uuid)
        if campaign is None:
            return False

        # Stale dialing cleanup (>60s with no connection)
        stale_cutoff = datetime.now(timezone.utc) - timedelta(seconds=_DIAL_TIMEOUT_SECS)
        stale_res = await db.execute(
            select(CampaignLead).where(
                CampaignLead.campaign_id == c_uuid,
                CampaignLead.call_status == "dialing",
                CampaignLead.started_at < stale_cutoff,
            )
        )
        stale_leads = stale_res.scalars().all()
        for stale in stale_leads:
            stale.attempts += 1
            stale.call_status = "no_answer" if stale.attempts >= _MAX_ATTEMPTS else "queued"
            stale.ended_at = datetime.now(timezone.utc)
            if stale.call_id:
                await release_call_slot(redis, str(stale.call_id), default_scope_resolver(str(campaign.tenant_id)))
            await db.commit()
            await publish_event(
                redis,
                campaign_channel(campaign_id),
                {
                    "type": "LEAD_STATUS_CHANGED",
                    "campaign_id": campaign_id,
                    "lead_id": str(stale.id),
                    "call_status": stale.call_status,
                    "lead_name": stale.lead_name,
                    "phone_number": stale.phone_number,
                    "outcome": "No Answer" if stale.call_status == "no_answer" else None,
                },
            )

        remaining = await db.scalar(
            select(CampaignLead.id)
            .where(CampaignLead.campaign_id == c_uuid, CampaignLead.call_status == "queued")
            .limit(1)
        )
        if remaining is None:
            in_flight = await db.scalar(
                select(CampaignLead.id)
                .where(
                    CampaignLead.campaign_id == c_uuid,
                    CampaignLead.call_status.in_(("dialing", "in_progress", "summarizing")),
                )
                .limit(1)
            )
            if in_flight is None:
                campaign.status = "completed"
                campaign.ended_at = datetime.now(timezone.utc)
                await db.commit()
                await mark_campaign_active(campaign_id, "completed")
                stats = await _update_campaign_counters(db, campaign_id)
                await publish_event(
                    redis,
                    campaign_channel(campaign_id),
                    {"type": "CAMPAIGN_COMPLETED", "campaign_id": campaign_id, "stats": stats},
                )
                return False
            return True

        scope = default_scope_resolver(str(campaign.tenant_id))
        if await active_slot_count(redis, scope) >= CALL_CONCURRENCY_MAX:
            return True

        lead = await _claim_next_lead(db, campaign_id)
        if lead is None:
            return True

        tenant_id = str(campaign.tenant_id)

    asyncio.create_task(_dial_lead(campaign_id, lead, tenant_id))
    return True


async def _pause_or_stop_in_flight(campaign_id: str, cancel_calls: bool) -> None:
    c_uuid = uuid.UUID(campaign_id) if isinstance(campaign_id, str) else campaign_id
    async with async_session_factory() as db:
        result = await db.execute(
            select(CampaignLead).where(
                CampaignLead.campaign_id == c_uuid,
                CampaignLead.call_status.in_(("dialing", "in_progress")),
            )
        )
        in_flight_leads = result.scalars().all()

        if cancel_calls:
            async with aiohttp.ClientSession() as http_session:
                for lead in in_flight_leads:
                    if lead.call_uuid:
                        try:
                            await vobiz_client.disconnect_call(http_session, lead.call_uuid)
                        except Exception:
                            logger.warning(f"[campaign_scheduler] Failed to hang up lead_id={lead.id}")

        if cancel_calls:
            await db.execute(
                update(CampaignLead)
                .where(CampaignLead.campaign_id == c_uuid, CampaignLead.call_status == "queued")
                .values(call_status="cancelled")
            )
            await db.commit()


async def start_campaign(campaign_id: str, concurrency: int | None = None) -> None:
    c_uuid = uuid.UUID(campaign_id) if isinstance(campaign_id, str) else campaign_id
    async with async_session_factory() as db:
        campaign = await db.get(Campaign, c_uuid)
        if campaign is None:
            raise ValueError("Campaign not found")
        campaign.status = "running"
        campaign.started_at = campaign.started_at or datetime.now(timezone.utc)
        if concurrency:
            campaign.concurrency_limit = concurrency
        await db.commit()

    await mark_campaign_active(campaign_id, "running")
    await publish_event(get_redis(), campaign_channel(campaign_id), {"type": "CAMPAIGN_STARTED", "campaign_id": campaign_id})


async def pause_campaign(campaign_id: str) -> None:
    c_uuid = uuid.UUID(campaign_id) if isinstance(campaign_id, str) else campaign_id
    async with async_session_factory() as db:
        campaign = await db.get(Campaign, c_uuid)
        if campaign is None:
            raise ValueError("Campaign not found")
        campaign.status = "paused"
        await db.commit()

    await mark_campaign_active(campaign_id, "paused")
    await publish_event(get_redis(), campaign_channel(campaign_id), {"type": "CAMPAIGN_PAUSED", "campaign_id": campaign_id})


async def resume_campaign(campaign_id: str, concurrency: int | None = None) -> None:
    await start_campaign(campaign_id, concurrency)


async def stop_campaign(campaign_id: str) -> None:
    c_uuid = uuid.UUID(campaign_id) if isinstance(campaign_id, str) else campaign_id
    async with async_session_factory() as db:
        campaign = await db.get(Campaign, c_uuid)
        if campaign is None:
            raise ValueError("Campaign not found")
        campaign.status = "cancelled"
        campaign.ended_at = datetime.now(timezone.utc)
        await db.commit()

    await mark_campaign_active(campaign_id, "stopped")
    await _pause_or_stop_in_flight(campaign_id, cancel_calls=True)
    await publish_event(get_redis(), campaign_channel(campaign_id), {"type": "CAMPAIGN_STOPPED", "campaign_id": campaign_id})


async def run_scheduler_loop(stop_event: asyncio.Event) -> None:
    """Started once per app instance in the FastAPI lifespan."""
    redis = get_redis()
    while not stop_event.is_set():
        try:
            campaign_ids = await redis.smembers(_ACTIVE_CAMPAIGNS_KEY)
            for campaign_id in campaign_ids:
                await _tick_campaign(campaign_id)
        except Exception:
            logger.exception("[campaign_scheduler] Tick loop error")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=_TICK_SECS)
        except asyncio.TimeoutError:
            pass
