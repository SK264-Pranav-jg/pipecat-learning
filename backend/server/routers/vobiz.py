import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import (
    RAG_BACKEND_DEFAULT,
    VOBIZ_AUTH_ID,
    VOBIZ_AUTH_TOKEN,
    VOBIZ_SAMPLE_RATE,
    get_public_url,
)
from backend.core.security import get_tenant
from backend.db.models import Tenant
from backend.db.repo import create_pending_call, get_call_by_id
from backend.db.session import get_db
from backend.services import vobiz_client
from backend.services.call_session import start_call_session
from backend.services.redis_client import get_redis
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

    try:
        result = await vobiz_client.place_call(
            session=request.app.state.http_session,
            redis=get_redis(),
            call_id=str(call.id),
            tenant_id=str(tenant.id),
            to_number=phone_number,
            answer_url=answer_url,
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
