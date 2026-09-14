import os
import asyncio 
from contextlib import asynccontextmanager 
import logging 
import uuid 
import sys 
import uvicorn 

# backend imports 
from backend.server.routes.kb_document import kb_docs_router  
from backend.server.routes.telephony import telephony_router 
from backend.core.config import * 

# logger import 
import structlog

# pipecat import 
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams , FastAPIWebsocketTransport 
from pipecat.serializers.vobiz import VobizFrameSerializer , parse_vobiz_start 
from pipecat.workers.runner import WorkerRunner
from pipecat.audio.filters.rnnoise_filter import RNNoiseFilter 
from pipecat.audio.utils import create_file_resampler

# fastapi imports 
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware 
from fastapi.responses import JSONResponse , Response , StreamingResponse 


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Starting up...")
    yield
    print("Shutting down...")

# app factory 
app = FastAPI(
    lifespan=lifespan, 
    title="Outbound Sales Agent",
    description="Pipecat outbound sales agent"
) 

app.add_middleware(
    CORSMiddleware, 
    allow_origins=["*"],
    allow_credentials=True, 
    allow_methods=["*"], 
    allow_headers=["*"], 
)

# including router endpoints 
app.include_router(kb_docs_router)
app.include_router(telephony_router)


# health endpoint 
@app.get("/",tags=["Health check"])
async def health(): 
    """ checks if server is running """ 
    return { 
        "status" : "ok" , 
        "service" : "outbound-sales-agent"
    }

# main websocket endpoint 
@app.websocket("/ws") 
async def websocket_endpoint(
    websocket : WebSocket , 
    provider : str | None = None , 
    call_id : str | None = None , 
): 
    """
    main websocket endpoint 
    """ 
    await websocket.accept() 



# entrypoint 
if __name__ == "__main__":
    uvicorn.run(
        "backend.server.app:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        log_level="info",
        workers=4,
    )
    




