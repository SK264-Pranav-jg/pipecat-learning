from fastapi import Request
from redis.asyncio import Redis

from backend.services.redis_client import get_redis


def get_redis_dep() -> Redis:
    return get_redis()


def get_runner(request: Request):
    """The single process-lifetime WorkerRunner created in app.py's lifespan."""
    return request.app.state.runner
