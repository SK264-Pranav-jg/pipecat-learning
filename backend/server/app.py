import uuid
import aiohttp
import asyncio 
import logging 
import time 

from backend.core.config import * 
from backend.utils import vobiz as vobiz_client

from fastapi import FastAPI , Depends , HTTPException , WebSocket , WebSocketDisconnect , WebSocketException 
from fastapi import status , Request
from fastapi.middleware.cors import CORSMiddleware 
from fastapi.responses import JSONResponse , Response 
from contextlib import asynccontextmanager

from pipecat.pipeline.runner import WorkerRunner 
from pipecat.serializers.vobiz import VobizFrameSerializer , parse_vobiz_start 
from pipecat.transports.websocket.fastapi import FastAPIWebsocketTransport , FastAPIWebsocketParams 
from pipecat.audio.filters.rnnoise_filter import RNNoiseFilter 

logger = logging.getLogger("colca.server") 

@asynccontextmanager
async def lifespan(app : FastAPI): 
    logger.info("starting server ")
    app.state.session = aiohttp.ClientSession() 
    yield 
    await app.state.session.close() 
    logger.info("Server shut down")
    


app = FastAPI(
    "Colca outbound voice bot" , 
    description = "Outbound Voice bot for colca" , 
    version="1.0.0",
    lifespan=lifespan, 
)

app.add_middleware(
    CORSMiddleware , 
    allow_origins = ["*"],
    allow_credentials = True , 
    allow_methods = ["*"], 
    allow_headers = ["*"], 
)

@app.get("/health", tags=["health"])
async def health_check():
    return {"status": "ok", "service": "colca-sales-agent"}


# telephony endpoints 
@app.post("/vobiz/calls",tags=["telephony"])
async def create_vobiz_call(request:Request):
    if not payload.phone_number:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,detail="Phone number required")
    if not WEBHOOK_ENDPOINT: 
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,detail="webhook endpoint not configured properly")
    
    call_id = str(uuid.uuid4())

    try: 
        public_url = get_public_url() 
        answer_url = f"{public_url}/answer?call_id={call_id}"
        logger.info(f"[vobiz/calls] Attempting call to {payload.phone_number} with answer_url={answer_url}")
        vobiz_res = await vobiz_client.trigger_outbound_call(
            session=request,
            to_number=payload.phone_number, 
            answer_url=answer_url,
        )

        call_uuid = vobiz_res.get("request_uuid") or vobiz_res.get("call_uuid") 
        logger.info(f"[vobiz/calls] Placed outbound call call_id={call_id} call_uuid={call_uuid}")
        return {
            "call_uuid" : call_uuid , 
            "phone_number" : payload.phone_number ,
        }
    except ValueError as exc: 
            logger.error(f"[vobiz/calls] Configuration error: {exc}")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,detail=f"Config err : {exc}")
    except Exception as exc: 
        logger.exception(f"[vobiz/calls] Failed to place outbound call for call_id={call_id}")
        raise HTTPException(status_code=502, detail=f"Failed to initiate Vobiz call: {exc}")

# Vobiz answer webhook 
@app.api_route("/answer", methods=["GET", "POST"], tags=["telephony"])
async def vobiz_answer_webhook(
    request: Request,
    call_id: str | None = None,
    CallUUID: str | None = None,
):
    """
    Vobiz hits this webhook when an outbound or inbound call connects.
    Returns XML instructing Vobiz to open the media WebSocket stream to /ws.
    """
    effective_call_id = call_id or CallUUID or ""
    logger.info(f"[answer] Vobiz answer webhook received call_id={effective_call_id}")
    try:
        public_url = get_public_url()
        xml_content = vobiz_client.build_stream_xml(
            public_url=public_url,
            call_id=effective_call_id,
        )
        return Response(content=xml_content, media_type="application/xml")
    except Exception as exc:
        logger.exception(f"[answer] Failed to build answer XML: {exc}")
        raise HTTPException(status_code=500, detail=f"Failed to generate answer XML: {exc}")
    

# vobiz call hangup 
@app.post("/vobiz/calls/{calls_id}/hangup",tags=["telephony"])
async def hangup_vobiz_call(call_id : str, request : Request): 
    call_uuid = call_id
    logger.info(f"[vobiz/hangup] Attempting disconnect call_id={call_id} call_uuid={call_uuid}")
    try:
        res = await vobiz_client.disconnect_call(request.app.state.session, call_uuid)
        logger.info(f"[vobiz/hangup] Disconnected call_id={call_id} call_uuid={call_uuid}")
        return {"call_id": call_id, "status": "disconnect_requested", "vobiz_response": res}
    except Exception as exc:
        logger.warning(f"[vobiz/hangup] Disconnect response for call_id={call_id}: {exc}")
        return {"call_id": call_id, "status": "disconnect_attempted", "detail": str(exc)}

# Main websocket pipeline 
@app.websocket("/ws")
async def websocket_endpoint( 
    websocket : Websocket , 
    call_id : str | None = None , 
    provider : str | None = None ) :

    await websocket.accept() 

    logger.info(f"[ws] Connection accepted call_id={call_id} provider={provider or 'browser'}")

    vobiz_serializer = None 
    if provider == "vobiz":
        parsed = await parse_vobiz_start(websocket)
        logger.info(f"[ws] Vobiz start parsed: stream_id={parsed.get('stream_id')} call_id={parsed.get('call_id')} format=({parsed.get('encoding')}, {parsed.get('sample_rate')})")

        # Vobiz's actual Call UUID for REST API hangup operations
        vobiz_call_uuid = (
            parsed.get("call_id")
            or (_active_vobiz_calls.get(call_id, {}).get("call_uuid"))
            or call_id
        )

        call_id = call_id or parsed.get("call_id")
        stream_id = parsed.get("stream_id") or ""
        vobiz_encoding = parsed.get("encoding") or VOBIZ_ENCODING
        vobiz_rate = parsed.get("sample_rate") or VOBIZ_SAMPLE_RATE

        vobiz_serializer = VobizFrameSerializer(
            stream_id=stream_id , 
            call_id=vobiz_call_uuid, 
            auth_id=VOBIZ_AUTH_ID ,
            auth_token=VOBIZ_AUTH_TOKEN, 
            params=VobizFrameSerializer.InputParams(
                vobiz_sample_rate=VOBIZ_SAMPLE_RATE, 
                encoding=VOBIZ_ENCODING,
                auto_hangup=True, 
            )
        )

    
    rnn_noise = RNNoiseFilter() 

    transport = FastAPIWebsocketTransport(
        websocket=websocket , 
        params=FastAPIWebsocketParams(
            add_wav_header=False , 
            serializer=vobiz_serializer , 
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_in_sample_rate=VOBIZ_SAMPLE_RATE , 
            audio_out_sample_rate=VOBIZ_SAMPLE_RATE, 
            audio_in_channels=1,
            audio_out_channels=1,
            audio_in_filter=rnn_noise))
    
    runner = WorkerRunner(handle_sigint=False) 

    try : 
        task = await build_pipeline(
            transport = transport ,
            call_id = call_id , 
        )

        await runner.run(task) 

    except WebSocketDisconnect:
        logger.info(f"[ws] WebSocket disconnected call_id={call_id}")
    except Exception:
        logger.exception(f"[ws] Pipeline error call_id={call_id}")


if __name__ == "__main__": 
    import uvicorn 
    uvicorn.run(
        "backend.server.app:app", 
        host="127.0.0.1",
        port=8000 , 
        reload=True, 
    )