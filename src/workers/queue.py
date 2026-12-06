"""Lightweight in-process job queue (thread pool). Idempotency comes from the atomic claim in process_call."""
import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from ..config import settings
from ..database import SessionLocal
from ..models import Call
from ..services.audit_service import process_with_retry

log = logging.getLogger(__name__)


class JobQueue:
    def __init__(self, mode: str | None = None, workers: int | None = None):
        self.mode = mode or settings.queue_mode
        self.pool = ThreadPoolExecutor(max_workers=workers or settings.worker_threads, thread_name_prefix="vg-worker") if self.mode == "thread" else None
        self.futures = []

    def enqueue(self, call_id: str):
        if self.pool is None:
            return process_with_retry(call_id)
        self.futures.append(self.pool.submit(process_with_retry, call_id))

    def drain(self, timeout: float | None = None):
        for f in list(self.futures):
            f.result(timeout=timeout)
        self.futures.clear()

    def recover_pending(self) -> int:
        """Re-enqueue calls left QUEUED/PROCESSING by a previous crash."""
        with SessionLocal() as db:
            ids = list(db.scalars(select(Call.call_id).where(Call.status.in_(["QUEUED"]))))
        for cid in ids:
            self.enqueue(cid)
        return len(ids)


queue = JobQueue()
