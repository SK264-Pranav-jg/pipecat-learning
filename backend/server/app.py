import os
import asyncio 
from contextlib import asynccontextmanager 
import logging 

from backend.core.config import * 


from fastapi import FastAPI , Request , WebSocket , WebSocketDisconnect , WebSocketException , websockets 

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Starting up...")
    yield
    print("Shutting down...")


app = FastAPI(lifespan=lifespan) 




