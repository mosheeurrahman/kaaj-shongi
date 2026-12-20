import asyncio
from contextlib import asynccontextmanager, suppress

from app.invoice_pdf_worker import run_worker

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes import router
from app.storage import create_supabase_client
import httpx


@asynccontextmanager
async def lifespan(app: FastAPI):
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
