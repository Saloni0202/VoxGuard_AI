from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api import analytics, audits, calls, health, policies
from .config import settings
from .database import init_db
from .seed import seed_policies
from .utils.logging_utils import setup_logging
from .workers.queue import queue


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.log_level)
    init_db()
    seed_policies()
    queue.recover_pending()
    yield


app = FastAPI(title="VoxGuard AI", version="1.0.0",
              description="Independent audit platform for AI voice agent transcripts. Policies are illustrative, not Yubi's.",
              lifespan=lifespan)
for r in (health.router, calls.router, audits.router, policies.router, analytics.router):
    app.include_router(r)
