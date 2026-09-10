"""
Vobiz CPaaS Telephony REST API Client.

Client helper for dispatching outbound phone calls and managing SIP call state via Vobiz REST API.
"""

import json 
import structlog 
import logging 
import urllib.parse 

import aiohttp 

from backend.core.config import * 

logger = logging.getLogger(__name__) 


async def trigger_outbound_call(
    session: aiohttp.ClientSession,
    to_number: str,
    answer_url: str,
    from_number: str | None = None,
) -> dict:
    """Place an outbound call via Vobiz's REST API.

    Args:
        session: Active aiohttp ClientSession.
        to_number: Destination phone number to dial.
        answer_url: Webhook URL Vobiz hits when the call is answered.
        from_number: Sender caller ID number. Defaults to VOBIZ_PHONE_NUMBER.

    Returns:
        JSON response dict from Vobiz API containing call_uuid / request_uuid.
    """
    auth_id = VOBIZ_AUTH_ID
    auth_token = VOBIZ_AUTH_TOKEN
    caller_id = from_number or VOBIZ_PHONE_NUMBER

    if not auth_id or not auth_token:
        raise ValueError("VOBIZ_AUTH_ID and VOBIZ_AUTH_TOKEN must be configured in environment")
    if not caller_id:
        raise ValueError("VOBIZ_PHONE_NUMBER must be configured in environment or passed in payload")

    url = f"https://api.vobiz.ai/api/v1/Account/{auth_id}/Call/"
    headers = {
        "Content-Type": "application/json",
        "X-Auth-ID": auth_id,
        "X-Auth-Token": auth_token,
    }
    payload = {
        "to": to_number,
        "from": caller_id,
        "answer_url": answer_url,
        "answer_method": "POST",
    }

    logger.info(f"[vobiz] Initiating call to={to_number} from={caller_id} answer_url={answer_url}")
    try:
        async with session.post(url, headers=headers, json=payload) as resp:
            text = await resp.text()
            logger.info(f"[vobiz] API response status={resp.status} body={text[:500]}")
            if resp.status not in (200, 201, 202):
                logger.error(f"[vobiz] API error ({resp.status}): {text}")
                raise RuntimeError(f"Vobiz API error ({resp.status}): {text}")
            data = json.loads(text)
            logger.info(f"[vobiz] Call initiated successfully: {data}")
            return data
    except aiohttp.ClientError as e:
        logger.error(f"[vobiz] Network error calling Vobiz API: {e}")
        raise RuntimeError(f"Network error calling Vobiz API: {e}")
    except json.JSONDecodeError as e:
        logger.error(f"[vobiz] Invalid JSON response from Vobiz: {e}")
        raise RuntimeError(f"Invalid JSON response from Vobiz: {e}")


async def disconnect_call(
    session: aiohttp.ClientSession,
    call_uuid: str,
) -> dict:
    """Disconnect an active Vobiz call by its call_uuid."""
    auth_id = VOBIZ_AUTH_ID
    auth_token = VOBIZ_AUTH_TOKEN

    url = f"https://api.vobiz.ai/api/v1/Account/{auth_id}/Call/{call_uuid}/"
    headers = {
        "X-Auth-ID": auth_id,
        "X-Auth-Token": auth_token,
    }

    logger.info(f"[vobiz] Terminating call call_uuid={call_uuid}")
    async with session.delete(url, headers=headers) as resp:
        text = await resp.text()
        if resp.status == 404:
            logger.info(f"[vobiz] Call {call_uuid} already terminated or not found (404)")
            return {}
        if resp.status not in (200, 202, 204):
            logger.error(f"[vobiz] Disconnect failed ({resp.status}): {text}")
            raise RuntimeError(f"Vobiz disconnect failed ({resp.status}): {text}")
        return json.loads(text) if text else {}


def build_stream_xml(
    public_url: str,
    call_id: str,
    encoding: str | None = None,
    sample_rate: int | None = None,
) -> str:
    """Build the Vobiz Answer XML instructing Vobiz to connect the call to our WebSocket.

    Args:
        public_url: Base HTTP/HTTPS URL (e.g. https://abcd.ngrok-free.app).
        call_id: Call correlation id to append to the WebSocket URL.
        encoding: Audio encoding override (defaults to VOBIZ_ENCODING).
        sample_rate: Wire sample rate override (defaults to VOBIZ_SAMPLE_RATE).
    """
    # Convert http(s):// domain to wss:// for WebSocket
    ws_base = public_url.replace("https://", "wss://").replace("http://", "ws://")
    ws_url = f"{ws_base}/ws?provider=vobiz&amp;call_id={call_id}"

    wire_encoding = encoding or VOBIZ_ENCODING
    wire_rate = sample_rate or VOBIZ_SAMPLE_RATE
    content_type = f"{wire_encoding};rate={wire_rate}"

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Response>\n'
        f'    <Stream bidirectional="true" audioTrack="inbound" contentType="{content_type}" keepCallAlive="true">\n'
        f'        {ws_url}\n'
        '    </Stream>\n'
        '</Response>'
    )





