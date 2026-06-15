from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.core.config import get_settings
from app.core.database import init_db, wait_for_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    wait_for_database()
    init_db()
    yield


settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Reliable notification microservice with idempotency, priority queue and status history.",
    lifespan=lifespan,
)
app.include_router(router, prefix=settings.api_prefix)
