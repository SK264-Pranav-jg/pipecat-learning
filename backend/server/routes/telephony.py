from fastapi import APIRouter , HTTPException 
from backend.core import config 
import logging 


telephony_router = APIRouter(prefix="/telephony",tags=["telephony"]) 

logger = logging.getLogger("server") 