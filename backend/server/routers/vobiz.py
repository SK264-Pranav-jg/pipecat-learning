import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import (
    RAG_BACKEND_DEFAULT,
    VOBIZ_AUTH_ID,
    VOBIZ_AUTH_TOKEN,
    VOBIZ_SAMPLE_RATE,
    get_public_url,
)
from backend.core.security import get_tenant
from backend.db.models import Call, Campaign, CampaignLead, Tenant
from backend.db.repo import create_pending_call, get_call_by_id
from backend.db.session import get_db
from backend.services import vobiz_client
from backend.services.call_session import start_call_session
from backend.services.concurrency import default_scope_resolver, release_call_slot
from backend.services.pubsub import call_channel, campaign_channel, publish_event
from backend.services.redis_client import get_redis
from backend.services.vobiz_hangup import parse_vobiz_hangup
from pipecat.serializers.vobiz import VobizFrameSerializer, parse_vobiz_start
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

logger = logging.getLogger("colca.vobiz")

router = APIRouter(tags=["telephony"])


@router.post("/vobiz/calls")
async def create_vobiz_call(
    request: Request,
    tenant: Tenant = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    payload = await request.json()
    phone_number = payload.get("phone_number")
    if not phone_number:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing 'phone_number'")

    lead_context = {k: v for k, v in payload.items() if k != "phone_number"}

    call = await create_pending_call(
        db, tenant, session_kind="vobiz", phone_number=phone_number, lead_context=lead_context
    )

    public_url = get_public_url()
    answer_url = f"{public_url}/answer?call_id={call.id}"
    hangup_url = f"{public_url}/vobiz/hangup-callback/{call.id}"

    try:
        result = await vobiz_client.place_call(
            session=request.app.state.http_session,
            redis=get_redis(),
            call_id=str(call.id),
            tenant_id=str(tenant.id),
            to_number=phone_number,
            answer_url=answer_url,
            hangup_url=hangup_url,
        )
    except vobiz_client.NoCallSlotAvailable as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Config error: {exc}")
    except Exception as exc:
        logger.exception(f"[vobiz/calls] Failed to place call call_id={call.id}")
        raise HTTPException(status_code=502, detail=f"Failed to initiate Vobiz call: {exc}")

    call_uuid = result.get("request_uuid") or result.get("call_uuid")
    call.vobiz_call_uuid = call_uuid
    await db.commit()

    return {"call_id": str(call.id), "call_uuid": call_uuid, "phone_number": phone_number}


@router.api_route("/answer", methods=["GET", "POST"])
async def vobiz_answer_webhook(request: Request, call_id: str | None = None, db: AsyncSession = Depends(get_db)):
    """Vobiz hits this when the callee answers. No X-Tenant-ID header here —
    Vobiz's servers call us, not the frontend — so tenant/lead context is
    recovered by looking up `calls` by `call_id`, which was inserted before
    the outbound call was ever placed.
    """
    if not call_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing call_id")

    call = await get_call_by_id(db, call_id)
    if call is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown call_id")

    public_url = get_public_url()
    xml_content = vobiz_client.build_stream_xml(public_url=public_url, call_id=call_id)
    return Response(content=xml_content, media_type="application/xml")


@router.api_route("/vobiz/hangup-callback/{call_id}", methods=["GET", "POST"])
@router.api_route("/vobiz/hangup-callback", methods=["GET", "POST"])
@router.api_route("/vobiz/hangup/{call_id}", methods=["GET", "POST"])
@router.api_route("/vobiz/hangup", methods=["GET", "POST"])
async def vobiz_hangup_webhook(request: Request, call_id: str | None = None, db: AsyncSession = Depends(get_db)):
    """Webhook Vobiz calls on call termination, rejection, busy line, or error.
    
    Parses Vobiz Hangup causes, SIP codes (486, 603, 408, etc.), and codes per
    https://www.vobiz.ai/docs/concepts/hangup-causes, then broadcasts instant
    real-time SSE updates to frontend clients.
    """
    params = dict(request.query_params)
    if request.method == "POST":
        try:
            form = await request.form()
            params.update(dict(form))
        except Exception:
            try:
                body = await request.json()
                if isinstance(body, dict):
                    params.update(body)
            except Exception:
                pass

    effective_call_id = call_id or params.get("call_id") or params.get("CallUUID") or params.get("call_uuid")
    if not effective_call_id:
        return {"status": "ignored", "reason": "No call_id or CallUUID provided"}

    call = await get_call_by_id(db, effective_call_id)
    if call is None and (params.get("CallUUID") or params.get("call_uuid")):
        v_uuid = params.get("CallUUID") or params.get("call_uuid")
        call = await db.scalar(select(Call).where(Call.vobiz_call_uuid == v_uuid))

    if call is None:
        logger.warning(f"[vobiz/hangup] Call not found for call_id={effective_call_id}")
        return {"status": "not_found"}

    hangup_code = (
        params.get("HangupCode")
        or params.get("hangup_code")
        or params.get("hangup_cause_code")
        or params.get("code")
    )
    hangup_cause = params.get("HangupCause") or params.get("hangup_cause") or params.get("cause")
    sip_code = params.get("SIPCode") or params.get("sip_code") or params.get("sipCode")
    hangup_source = params.get("HangupSource") or params.get("hangup_source")
    call_status = params.get("CallStatus") or params.get("call_status")
    duration = params.get("Duration") or params.get("CallDuration") or params.get("BillDuration")

    parsed = parse_vobiz_hangup(code=hangup_code, cause=hangup_cause, status=call_status, sip_code=sip_code)
    logger.info(
        f"[vobiz/hangup] call_id={call.id} code={parsed['code']} cause={parsed['cause']} "
        f"telco_status={parsed['telco_status']} outcome={parsed['outcome']}"
    )

    call.telco_status = parsed["telco_status"]
    call.telco_code = parsed["code"]
    ended_at = datetime.now(timezone.utc)
    call.ended_at = call.ended_at or ended_at
    if duration and (call.call_duration_secs is None or call.call_duration_secs == 0):
        try:
            call.call_duration_secs = int(duration)
        except (ValueError, TypeError):
            pass

    # If call ended before pipeline completed (e.g. busy, rejected, unanswered, canceled, failed)
    if not call.outcome or call.outcome in ("Call interrupted", "Pending"):
        call.outcome = parsed["outcome"]
        if not call.ai_summary:
            call.ai_summary = {
                "summary": f"Call ended with status: {parsed['cause']} ({parsed['description']}).",
                "key_points": [
                    f"Telco Status: {parsed['telco_status'].upper()}",
                    f"Hangup Source: {hangup_source or 'Carrier/Destination'}",
                ],
                "key_highlights": [f"Hangup Cause: {parsed['cause']} (Code {parsed['code']})"],
                "outcome": parsed["outcome"],
                "meeting_booked": False,
                "meeting_time": None,
                "lead_sentiment": "negative" if parsed["telco_status"] == "rejected" else "neutral",
                "next_steps": (
                    "Retry call at a later time" if parsed["should_retry"] else "Mark lead contact as uncontactable"
                ),
            }

    await db.commit()

    # Release call slot in Redis
    redis = get_redis()
    tenant = await db.get(Tenant, call.tenant_id)
    tenant_id_str = str(tenant.id) if tenant else "default"
    scope = default_scope_resolver(tenant_id_str)
    await release_call_slot(redis, str(call.id), scope)

    insights_payload = {
        "call_id": str(call.id),
        "tenant_id": tenant_id_str,
        "phone_number": call.phone_number,
        "started_at": call.started_at.isoformat() if call.started_at else None,
        "ended_at": call.ended_at.isoformat() if call.ended_at else None,
        "transcript": call.transcript or [],
        "outcome": call.outcome,
        "telco_status": call.telco_status,
        "telco_code": call.telco_code,
        "call_duration_secs": call.call_duration_secs or 0,
        "ai_summary": call.ai_summary,
        "summary_pending": False,
        "lead_context": call.lead_context,
    }

    # Broadcast real-time SSE to single call channel
    await publish_event(
        redis,
        call_channel(str(call.id)),
        {
            "type": "CALL_DISCONNECTED",
            "call_id": str(call.id),
            "ended_at": call.ended_at.isoformat(),
            "telco_status": call.telco_status,
            "telco_code": call.telco_code,
            "outcome": call.outcome,
            "insights": insights_payload,
        },
    )

    await publish_event(
        redis,
        call_channel(str(call.id)),
        {
            "type": "SUMMARY_READY",
            "call_id": str(call.id),
            "insights": insights_payload,
        },
    )

    # If call belongs to a CampaignLead:
    if call.campaign_lead_id:
        lead = await db.get(CampaignLead, call.campaign_lead_id)
        if lead:
            lead.outcome = call.outcome
            lead.ended_at = call.ended_at
            lead.call_duration_secs = call.call_duration_secs
            if parsed["should_retry"] and lead.call_status == "dialing":
                lead.attempts += 1
                lead.call_status = parsed["campaign_lead_status"] if lead.attempts >= 3 else "queued"
            else:
                lead.call_status = parsed["campaign_lead_status"]

            await db.commit()

            # Recalculate campaign counters in DB
            stats = None
            campaign = await db.get(Campaign, lead.campaign_id)
            if campaign:
                leads_res = await db.execute(
                    select(CampaignLead).where(CampaignLead.campaign_id == campaign.id)
                )
                all_leads = leads_res.scalars().all()
                campaign.dialed_leads = sum(1 for l in all_leads if l.call_status != "queued")
                campaign.connected_leads = sum(
                    1 for l in all_leads if l.call_status in ("in_progress", "summarizing", "completed")
                )
                campaign.completed_leads = sum(1 for l in all_leads if l.call_status == "completed")
                campaign.meeting_booked_count = sum(1 for l in all_leads if l.outcome == "Meeting Booked")
                await db.commit()
                stats = {
                    "total": campaign.total_leads,
                    "dialed": campaign.dialed_leads,
                    "connected": campaign.connected_leads,
                    "completed": campaign.completed_leads,
                    "meeting_booked": campaign.meeting_booked_count,
                }

            await publish_event(
                redis,
                campaign_channel(str(lead.campaign_id)),
                {
                    "type": "LEAD_STATUS_CHANGED",
                    "campaign_id": str(lead.campaign_id),
                    "lead_id": str(lead.id),
                    "call_id": str(call.id),
                    "call_status": lead.call_status,
                    "lead_name": lead.lead_name,
                    "phone_number": lead.phone_number,
                    "outcome": lead.outcome,
                    "sentiment": lead.sentiment,
                    "telco_status": call.telco_status,
                    "telco_code": call.telco_code,
                    "call_duration_secs": lead.call_duration_secs,
                    "ended_at": lead.ended_at.isoformat() if lead.ended_at else None,
                    "stats": stats,
                },
            )

    return {
        "status": "ok",
        "call_id": str(call.id),
        "telco_status": call.telco_status,
        "telco_code": call.telco_code,
        "outcome": call.outcome,
    }


@router.post("/vobiz/calls/{call_id}/hangup")
async def hangup_vobiz_call(call_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    call = await get_call_by_id(db, call_id)
    if call is None or not call.vobiz_call_uuid:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found or not yet connected")

    try:
        res = await vobiz_client.disconnect_call(request.app.state.http_session, call.vobiz_call_uuid)
        return {"call_id": call_id, "status": "disconnect_requested", "vobiz_response": res}
    except Exception as exc:
        logger.warning(f"[vobiz/hangup] Disconnect response for call_id={call_id}: {exc}")
        return {"call_id": call_id, "status": "disconnect_attempted", "detail": str(exc)}


@router.websocket("/vobiz/ws")
async def vobiz_websocket(websocket: WebSocket, call_id: str, db: AsyncSession = Depends(get_db)):
    await websocket.accept()

    call = await get_call_by_id(db, call_id)
    if call is None:
        logger.error(f"[vobiz/ws] Unknown call_id={call_id}, closing")
        await websocket.close(code=1008)
        return

    tenant = await db.get(Tenant, call.tenant_id)
    if tenant is None:
        logger.error(f"[vobiz/ws] Unknown tenant for call_id={call_id}, closing")
        await websocket.close(code=1008)
        return

    parsed = await parse_vobiz_start(websocket)
    logger.info(
        f"[vobiz/ws] call_id={call_id} stream_id={parsed.get('stream_id')} "
        f"format=({parsed.get('encoding')}, {parsed.get('sample_rate')})"
    )

    vobiz_sample_rate = parsed.get("sample_rate") or VOBIZ_SAMPLE_RATE
    serializer = VobizFrameSerializer(
        stream_id=parsed.get("stream_id") or "",
        call_id=call.vobiz_call_uuid or parsed.get("call_id"),
        auth_id=VOBIZ_AUTH_ID,
        auth_token=VOBIZ_AUTH_TOKEN,
        params=VobizFrameSerializer.InputParams(
            vobiz_sample_rate=vobiz_sample_rate,
            encoding=parsed.get("encoding") or "audio/x-mulaw",
            auto_hang_up=True,
            hangup_method="both",
        ),
    )

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            add_wav_header=False,
            serializer=serializer,
        ),
    )

    call.started_at = call.started_at or datetime.now(timezone.utc)
    await db.commit()

    runner = websocket.app.state.runner

    try:
        await start_call_session(
            runner=runner,
            transport=transport,
            call_id=str(call.id),
            tenant_id=str(tenant.id),
            tenant_slug=tenant.slug,
            persona=tenant.persona,
            lead_context=call.lead_context or {},
            rag_backend_name=RAG_BACKEND_DEFAULT,
            audio_in_sample_rate=vobiz_sample_rate,
            audio_out_sample_rate=vobiz_sample_rate,
            campaign_lead_id=str(call.campaign_lead_id) if call.campaign_lead_id else None,
        )
    except WebSocketDisconnect:
        logger.info(f"[vobiz/ws] Disconnected call_id={call_id}")
    except Exception:
        logger.exception(f"[vobiz/ws] Pipeline error call_id={call_id}")
