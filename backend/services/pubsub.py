"""Redis pub/sub fan-out for SSE endpoints.

Decouples "which app instance ran a call/campaign tick" from "which app
instance holds a given browser's SSE connection" — any instance can publish
an event, and whichever instance is holding the relevant `EventSourceResponse`
relays it to its browser.
"""

import json
from collections.abc import AsyncIterator
from typing import Any

from redis.asyncio import Redis

CALL_CHANNEL_PREFIX = "sse:call:"
CAMPAIGN_CHANNEL_PREFIX = "sse:campaign:"

# How long an idle SSE stream waits between checking for new pubsub messages
# before sending a keep-alive comment (prevents proxies from closing the
# connection on inactivity).
_KEEPALIVE_SECS = 15.0


def call_channel(call_id: str) -> str:
    return f"{CALL_CHANNEL_PREFIX}{call_id}"


def campaign_channel(campaign_id: str) -> str:
    return f"{CAMPAIGN_CHANNEL_PREFIX}{campaign_id}"


async def publish_event(redis: Redis, channel: str, event: dict[str, Any]) -> None:
    await redis.publish(channel, json.dumps(event))


async def sse_stream(
    redis: Redis,
    channel: str,
    initial_event: dict[str, Any] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Yield dicts suitable for `sse_starlette.EventSourceResponse`.

    Emits `initial_event` first (if given) so a client connecting mid-call
    doesn't stall waiting for the next state change, then relays every
    message published to `channel` until the client disconnects.
    """
    if initial_event is not None:
        yield {"data": json.dumps(initial_event)}

    pubsub = redis.pubsub()
    await pubsub.subscribe(channel)
    try:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=_KEEPALIVE_SECS)
            if message is None:
                yield {"comment": "keep-alive"}
                continue
            yield {"data": message["data"]}
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()
