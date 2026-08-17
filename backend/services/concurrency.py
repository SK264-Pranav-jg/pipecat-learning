"""Redis-backed global call-slot semaphore.

The Vobiz account can sustain only a fixed number of concurrent calls
(``CALL_CONCURRENCY_MAX``). Every Vobiz call — whether a single "Call this
number" click or one leg of a running campaign — must hold a slot for its
entire duration. Slots are tracked in a Redis sorted set keyed by a `scope`
(currently always "global", see `default_scope_resolver`) so the cap holds
across every tenant and every app instance, not just within one process.

Self-healing: slot holders heartbeat their score every
`CALL_SLOT_HEARTBEAT_SECS`. Any acquire attempt first sweeps out members
whose score is older than `CALL_SLOT_TTL_SECS` — so a crashed process's slot
is reclaimed by the very next acquire from anywhere, with no separate reaper
process needed.
"""

import time

from redis.asyncio import Redis

from backend.core.config import CALL_CONCURRENCY_MAX, CALL_SLOT_TTL_SECS

_ACQUIRE_SCRIPT = """
local key = KEYS[1]
local member = ARGV[1]
local max_slots = tonumber(ARGV[2])
local ttl = tonumber(ARGV[3])
local now = tonumber(ARGV[4])

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - ttl)

if redis.call('ZCARD', key) < max_slots then
    redis.call('ZADD', key, now, member)
    return 1
end
return 0
"""


def default_scope_resolver(tenant_id: str) -> str:
    """Every tenant shares one global pool today.

    Flip to per-tenant limits later by swapping this for `lambda t: t` —
    no other code in `concurrency.py` needs to change.
    """
    return "global"


def _slot_key(scope: str) -> str:
    return f"callslot:{scope}:active"


async def acquire_call_slot(
    redis: Redis,
    call_id: str,
    scope: str = "global",
    max_slots: int = CALL_CONCURRENCY_MAX,
) -> bool:
    """Attempt to claim one of `max_slots` concurrent-call slots for `scope`.

    Returns True if a slot was granted (caller now owns it and must call
    `release_call_slot` exactly once when the call ends, and should run
    `heartbeat_call_slot` periodically while the call is live).
    """
    now = time.time()
    granted = await redis.eval(
        _ACQUIRE_SCRIPT, 1, _slot_key(scope), call_id, str(max_slots), str(CALL_SLOT_TTL_SECS), str(now)
    )
    return bool(granted)


async def heartbeat_call_slot(redis: Redis, call_id: str, scope: str = "global") -> None:
    await redis.zadd(_slot_key(scope), {call_id: time.time()})


async def release_call_slot(redis: Redis, call_id: str, scope: str = "global") -> None:
    await redis.zrem(_slot_key(scope), call_id)


async def active_slot_count(redis: Redis, scope: str = "global") -> int:
    now = time.time()
    await redis.zremrangebyscore(_slot_key(scope), "-inf", now - CALL_SLOT_TTL_SECS)
    return await redis.zcard(_slot_key(scope))
