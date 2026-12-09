from datetime import datetime, timedelta
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import now
from .models import Event, Job, Outbox

LEASE_SECONDS = 180
MAX_ATTEMPTS = 3


class JobView(BaseModel):
    id: UUID
    upload_id: UUID
    filename: str
    status: str
    stage: str
    attempt: int
    error_code: str | None
    created_at: datetime
    updated_at: datetime


class JobPage(BaseModel):
    items: list[JobView]
    next_cursor: UUID | None


class EventView(BaseModel):
    sequence: int
    code: str
    level: str
    message: str
    created_at: datetime


def event(db: Session, job: Job, code: str, message: str, level: str = "info") -> None:
    # The caller holds the job row lock or is inserting the job in this transaction.
    seq = db.scalar(select(func.max(Event.sequence)).where(Event.job_id == job.id)) or 0
    db.add(Event(job_id=job.id, sequence=seq + 1, code=code, message=message, level=level))


def transition(job: Job, status: str, stage: str, error: str | None = None, *, lease_seconds: int = LEASE_SECONDS) -> None:
    job.status, job.stage, job.error_code = status, stage, error
    job.updated_at = now()
    job.lease_until = now() + timedelta(seconds=lease_seconds) if status == "running" else None


def retry(db: Session, job: Job, code: str) -> None:
    if job.attempt >= MAX_ATTEMPTS:
        transition(job, "failed", "finished", code)
        event(db, job, code, "Inspection stopped after exhausting its retry budget.", "error")
    else:
        transition(job, "retrying", "waiting")
        db.add(Outbox(job_id=job.id, next_attempt=now() + timedelta(seconds=5 * job.attempt)))
        event(db, job, code, "Inspection will be retried.", "warning")
