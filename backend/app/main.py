import asyncio
import logging
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.invoice_pdf_worker import run_worker
from app.routes import router
from app.storage import create_supabase_client


def _exclude_geocoder_urls(record):
    # HTTPX includes the API key and address in the logged URL.
    return not any(isinstance(arg, httpx.URL) and arg.host == "api.geoapify.com" for arg in (record.args or ()))


def _hide_search_queries(record):
    # Keep Uvicorn's method, path and status without recording customer pins.
    args = record.args
    if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
        path = args[2].partition("?")[0]
        if path.rstrip("/") in ("/api/marketplace/providers", "/api/marketplace/services/search"):
            record.args = (*args[:2], path, *args[3:])
    return True


logging.getLogger("httpx").addFilter(_exclude_geocoder_urls)
logging.getLogger("uvicorn.access").addFilter(_hide_search_queries)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Share the storage client and let the worker finish its current claim on shutdown."""
    async with httpx.AsyncClient(timeout=60.0) as http_client:
        app.state.supabase = await create_supabase_client(http_client)
        stop = asyncio.Event()
        app.state.queue_wake = asyncio.Event()
        worker = asyncio.create_task(run_worker(False, stop, app.state.queue_wake))
        try:
            yield
        finally:
            stop.set()
            app.state.queue_wake.set()
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(worker, timeout=35)


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_urls,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After", "Content-Disposition"],
)
app.include_router(router)
