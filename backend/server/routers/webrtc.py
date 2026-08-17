"""Browser WebRTC offer/answer endpoint — the real-WebRTC replacement for the
plain-websocket transport the frontend previously used for "Test in browser".

Vobiz calls (`vobiz.py`) always draw from the global call-slot semaphore
since they're a property of the shared Vobiz account. Browser WebRTC test
calls never touch Vobiz — audio flows directly between the browser and this
process — so they're exempt from that cap entirely.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import RAG_BACKEND_DEFAULT
from backend.db.models import Tenant
from backend.db.repo import get_call_by_id
from backend.db.session import get_db
from backend.pipecat.transports import webrtc_transport_params
from backend.services.call_session import start_call_session
from pipecat.transports.smallwebrtc.request_handler import (
    ConnectionMode,
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

logger = logging.getLogger("colca.webrtc")

router = APIRouter(tags=["webrtc"])

_request_handler = SmallWebRTCRequestHandler(connection_mode=ConnectionMode.MULTIPLE)

# Populated by app.py's lifespan so the connection callback below can reach
# the process-lifetime WorkerRunner without threading it through the request
# handler's callback signature (which pipecat owns and doesn't accept extra
# args for).
_runner_holder: dict = {"runner": None}


def set_runner(runner) -> None:
    _runner_holder["runner"] = runner


class WebRTCOfferBody(BaseModel):
    sdp: str
    type: str
    pc_id: str | None = None
    restart_pc: bool | None = None


class WebRTCPatchCandidate(BaseModel):
    candidate: str
    sdp_mid: str | None = None
    sdp_mline_index: int | None = None


class WebRTCPatchBody(BaseModel):
    pc_id: str
    candidates: list[WebRTCPatchCandidate]


@router.patch("/webrtc/offer")
async def webrtc_offer_patch(body: WebRTCPatchBody, call_id: str):
    """Late (trickled) ICE candidates the client gathers after the initial
    offer/answer exchange — sent to this same URL by
    @pipecat-ai/small-webrtc-transport's `flushIceCandidates()`.
    """
    request = SmallWebRTCPatchRequest(
        pc_id=body.pc_id,
        candidates=[
            IceCandidate(candidate=c.candidate, sdp_mid=c.sdp_mid, sdp_mline_index=c.sdp_mline_index)
            for c in body.candidates
        ],
    )
    await _request_handler.handle_patch_request(request)
    return {"status": "ok"}


@router.post("/webrtc/offer")
async def webrtc_offer(body: WebRTCOfferBody, call_id: str, db: AsyncSession = Depends(get_db)):
    call = await get_call_by_id(db, call_id)
    if call is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown call_id")

    tenant = await db.get(Tenant, call.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown tenant")

    async def _on_new_connection(webrtc_connection):
        transport = SmallWebRTCTransport(webrtc_connection=webrtc_connection, params=webrtc_transport_params())
        runner = _runner_holder["runner"]
        await start_call_session(
            runner=runner,
            transport=transport,
            call_id=str(call.id),
            tenant_id=str(tenant.id),
            tenant_slug=tenant.slug,
            persona=tenant.persona,
            lead_context=call.lead_context or {},
            rag_backend_name=RAG_BACKEND_DEFAULT,
            audio_in_sample_rate=16000,
            audio_out_sample_rate=16000,
        )

    request = SmallWebRTCRequest(
        sdp=body.sdp, type=body.type, pc_id=body.pc_id, restart_pc=body.restart_pc
    )
    answer = await _request_handler.handle_web_request(request, _on_new_connection)
    return answer
