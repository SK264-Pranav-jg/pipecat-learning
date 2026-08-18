"""Vobiz CPaaS REST helpers for outbound calling and stream XML generation.

`place_call` wraps the concurrency slot acquire/release around the REST call
so a slot is never held longer than "the call is actually placed" — if the
REST call itself fails, the slot is released immediately rather than
leaking until its TTL expires.
"""

import json
import logging
from typing import Any

import aiohttp
from redis.asyncio import Redis

from backend.core.config import (
    VOBIZ_AUTH_ID,
    VOBIZ_AUTH_TOKEN,
    VOBIZ_ENCODING,
    VOBIZ_PHONE_NUMBER,
    VOBIZ_SAMPLE_RATE,
)
from backend.services.concurrency import acquire_call_slot, default_scope_resolver, release_call_slot

logger = logging.getLogger("colca.vobiz_client")


class NoCallSlotAvailable(Exception):
    """Raised when the global Vobiz concurrency cap is reached."""


async def place_call(
    session: aiohttp.ClientSession,
    redis: Redis,
    call_id: str,
    tenant_id: str,
    to_number: str,
    answer_url: str,
    hangup_url: str | None = None,
    from_number: str | None = None,
) -> dict:
    """Acquire a call slot, place the call via Vobiz REST, release the slot on failure.

    On success, the slot stays held — it transfers to the running
    PipelineWorker's heartbeat once `/ws` connects and is released by
    `call_session.py`'s `on_pipeline_finished` handler or the `/vobiz/hangup` callback.
    """
    scope = default_scope_resolver(tenant_id)
    granted = await acquire_call_slot(redis, call_id, scope)
    if not granted:
        raise NoCallSlotAvailable("All lines are busy right now. Please try again shortly.")

    try:
        return await trigger_outbound_call(
            session=session,
            to_number=to_number,
            answer_url=answer_url,
            hangup_url=hangup_url,
            from_number=from_number,
        )
    except Exception:
        await release_call_slot(redis, call_id, scope)
        raise


async def trigger_outbound_call(
    session: aiohttp.ClientSession,
    to_number: str,
    answer_url: str,
    hangup_url: str | None = None,
    from_number: str | None = None,
) -> dict:
    """Place an outbound call via Vobiz's REST API.

    Returns the JSON response dict containing call_uuid / request_uuid.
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
    payload: dict[str, Any] = {
        "to": to_number,
        "from": caller_id,
        "answer_url": answer_url,
        "answer_method": "POST",
    }

    if hangup_url:
        payload["hangup_url"] = hangup_url
        payload["hangup_method"] = "POST"

    logger.info(f"[vobiz] Initiating call to={to_number} from={caller_id} answer_url={answer_url} hangup_url={hangup_url}")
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


async def disconnect_call(session: aiohttp.ClientSession, call_uuid: str) -> dict:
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
        if resp.status not in (200, 202, 204):
            logger.error(f"[vobiz] Disconnect failed ({resp.status}): {text}")
            raise RuntimeError(f"Vobiz disconnect failed ({resp.status}): {text}")
        return json.loads(text) if text else {}


def build_stream_xml(public_url: str, call_id: str) -> str:
    """Build the Vobiz Answer XML instructing Vobiz to connect the call to our WebSocket."""
    ws_base = public_url.replace("https://", "wss://").replace("http://", "ws://")
    ws_url = f"{ws_base}/vobiz/ws?call_id={call_id}"

    content_type = f"{VOBIZ_ENCODING};rate={VOBIZ_SAMPLE_RATE}"

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f'    <Stream bidirectional="true" audioTrack="inbound" contentType="{content_type}" keepCallAlive="true">\n'
        f"        {ws_url}\n"
        "    </Stream>\n"
        "</Response>"
    )
