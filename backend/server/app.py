import asyncio
import logging
from contextlib import asynccontextmanager

import aiohttp
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pipecat.workers.runner import WorkerRunner

from backend.server.routers import calls, campaigns, companies, enrichment, kb, leads, vobiz, webrtc
from backend.services import campaign_scheduler
from backend.services.redis_client import close_redis, get_redis

logger = logging.getLogger("colca.server")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting server")

    app.state.http_session = aiohttp.ClientSession()

    # One process-lifetime WorkerRunner, not one per connection — sessions
    # are added/removed from it over the app's whole lifetime via
    # `runner.add_workers()` in call_session.py. `auto_end=False` keeps it
    # alive with zero active workers between calls, which is what a
    # long-lived FastAPI host needs (the default `auto_end=True` would exit
    # the runner the moment the first call ends).
    app.state.runner = WorkerRunner(handle_sigint=False)
    runner_task = asyncio.create_task(app.state.runner.run(auto_end=False))
    webrtc.set_runner(app.state.runner)

    scheduler_stop_event = asyncio.Event()
    scheduler_task = asyncio.create_task(campaign_scheduler.run_scheduler_loop(scheduler_stop_event))

    # Confirm Redis is reachable at startup rather than failing lazily on
    # the first request.
    await get_redis().ping()

    yield

    scheduler_stop_event.set()
    await scheduler_task

    await app.state.runner.cancel()
    runner_task.cancel()
    try:
        await runner_task
    except asyncio.CancelledError:
        pass

    await app.state.http_session.close()
    await close_redis()
    logger.info("Server shut down")


app = FastAPI(
    title="Colca outbound voice bot",
    description="Multi-tenant outbound sales voice agent",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["health"])
async def health_check():
    return {"status": "ok", "service": "colca-sales-agent"}


app.include_router(calls.router)
app.include_router(vobiz.router)
app.include_router(webrtc.router)
app.include_router(companies.router)
app.include_router(kb.router)
app.include_router(campaigns.router)
app.include_router(leads.router)
app.include_router(enrichment.router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.server.app:app", host="127.0.0.1", port=8000, reload=True)
