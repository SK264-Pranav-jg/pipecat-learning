from fastapi import APIRouter , HTTPException , Request , status
import logging 

# backend imports 
from backend.core.config import * 
from backend.core.utils import vobiz as vobiz_client 

telephony_router = APIRouter(tags=["telephony"]) 

logger = logging.getLogger("server") 

@telephony_router.post("/vobiz/calls" , tags=["telephony"]) 
async def create_vobiz_call(payload : PreCallContextRequest , request : Request): 
    """ Place an outbound call via vobiz , and triggers the dial for outbound calling """ 
    if not payload.phone_number: 
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST , detail="Phone number is required")
    if not WEBHOOK_URL: 
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR , detail="Webhook url not configured properly")




@telephony_router.api_route("/answer" , methods=["GET","POST"] , tags=["telephony"]) 
async def vobiz_answer_webhook(
    request : Request , 
    call_id : str | None = None ,
): 
    """ vobiz calls this answer webhook when an outbound call connects and 
    returns the application xml to the client """ 
    