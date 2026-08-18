"""Builds and runs one call's PipelineWorker end-to-end.

Both telephony (Vobiz) and browser (WebRTC) entry points funnel through
`start_call_session` after they've already inserted the `calls` row and
built a transport — this is the shared "wire it up and run it" step so
slot-heartbeat, transcript persistence, summary kickoff, campaign-lead
updates, and SSE publication all happen exactly once, in exactly one place,
regardless of which transport is in play.
"""

import asyncio
import logging
from datetime import datetime, timezone

from pipecat.frames.frames import LLMRunFrame
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.transports.base_transport import BaseTransport
from sqlalchemy import select

import uuid
from backend.core.config import CALL_SLOT_HEARTBEAT_SECS
from backend.db.models import Call, CampaignLead
from backend.db.session import async_session_factory
from backend.pipecat.pipeline import CallContext, build_pipeline
from backend.services import summary as summary_service
from backend.services.concurrency import default_scope_resolver, heartbeat_call_slot, release_call_slot
from backend.services.pubsub import call_channel, campaign_channel, publish_event
from backend.services.rag.ingest import get_read_backend
from backend.services.redis_client import get_redis

logger = logging.getLogger("colca.call_session")


async def start_call_session(
    runner,
    transport: BaseTransport,
    call_id: str,
    tenant_id: str,
    tenant_slug: str,
    persona: dict,
    lead_context: dict,
    rag_backend_name: str,
    audio_in_sample_rate: int = 16000,
    audio_out_sample_rate: int = 24000,
    campaign_lead_id: str | None = None,
    call_slot_scope: str | None = None,
) -> PipelineWorker:
    call_uuid = uuid.UUID(call_id) if isinstance(call_id, str) else call_id
    call_ctx = CallContext(
        call_id=str(call_uuid),
        tenant_id=str(tenant_id),
        tenant_slug=tenant_slug,
        rag_backend=get_read_backend(rag_backend_name),
        transcript=[],
    )

    pipeline, aggregator = build_pipeline(transport, call_ctx, persona, lead_context)

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=audio_in_sample_rate,
            audio_out_sample_rate=audio_out_sample_rate,
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
        app_resources=call_ctx,
    )

    scope = call_slot_scope or default_scope_resolver(tenant_id)
    heartbeat_task: asyncio.Task | None = None
    cleanup_ran = False

    async def _heartbeat_loop():
        redis = get_redis()
        while True:
            await asyncio.sleep(CALL_SLOT_HEARTBEAT_SECS)
            await heartbeat_call_slot(redis, str(call_uuid), scope)

    @transport.event_handler("on_client_connected")
    async def on_client_connected(_transport, _client):
        nonlocal heartbeat_task
        logger.info(f"[call_session] call_id={call_id} client connected")
        heartbeat_task = asyncio.create_task(_heartbeat_loop())
        connected_at = datetime.now(timezone.utc)

        async with async_session_factory() as db:
            call = await db.scalar(select(Call).where(Call.id == call_uuid))
            if call is not None and call.started_at is None:
                call.started_at = connected_at
                await db.commit()

            if campaign_lead_id:
                try:
                    c_lead_uuid = uuid.UUID(campaign_lead_id) if isinstance(campaign_lead_id, str) else campaign_lead_id
                    lead = await db.scalar(select(CampaignLead).where(CampaignLead.id == c_lead_uuid))
                    if lead is not None:
                        lead.call_status = "in_progress"
                        lead.started_at = lead.started_at or connected_at
                        await db.commit()

                        await publish_event(
                            get_redis(),
                            campaign_channel(str(lead.campaign_id)),
                            {
                                "type": "LEAD_STATUS_CHANGED",
                                "campaign_id": str(lead.campaign_id),
                                "lead_id": str(lead.id),
                                "call_id": str(call_uuid),
                                "call_status": "in_progress",
                                "lead_name": lead.lead_name,
                                "phone_number": lead.phone_number,
                                "started_at": lead.started_at.isoformat() if lead.started_at else None,
                            },
                        )
                except Exception:
                    logger.exception(f"[call_session] Failed updating campaign lead status on connect: {campaign_lead_id}")

        aggregator.user().context.add_message(
            {"role": "system", "content": "The call has connected. Greet the caller now."}
        )
        await worker.queue_frame(LLMRunFrame())
        await publish_event(
            get_redis(),
            call_channel(str(call_uuid)),
            {"type": "CALL_CONNECTED", "call_id": str(call_uuid)},
        )

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _client):
        logger.info(f"[call_session] call_id={call_id} client disconnected")

    @worker.event_handler("on_pipeline_finished")
    async def on_pipeline_finished(_worker, _frame):
        nonlocal cleanup_ran
        if cleanup_ran:
            return
        cleanup_ran = True

        if heartbeat_task is not None:
            heartbeat_task.cancel()

        redis = get_redis()
        await release_call_slot(redis, str(call_uuid), scope)

        ended_at = datetime.now(timezone.utc)

        async with async_session_factory() as db:
            call = await db.scalar(select(Call).where(Call.id == call_uuid))
            if call is None:
                logger.warning(f"[call_session] call_id={call_id} not found at finish, skipping persistence")
                return

            call.transcript = call_ctx.transcript
            call.ended_at = ended_at
            if call.started_at is not None:
                call.call_duration_secs = int((ended_at - call.started_at).total_seconds())
            await db.commit()

        await publish_event(
            redis,
            call_channel(str(call_uuid)),
            {"type": "CALL_DISCONNECTED", "call_id": str(call_uuid), "ended_at": ended_at.isoformat()},
        )

        try:
            await summary_service.generate_and_persist_summary(str(call_uuid), campaign_lead_id=campaign_lead_id)
        except Exception:
            logger.exception(f"[call_session] summary generation failed for call_id={call_id}")

    await runner.add_workers(worker)
    return worker
