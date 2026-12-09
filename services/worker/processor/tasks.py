import logging
from dataclasses import dataclass
from hashlib import sha256, sha512
from uuid import UUID

from celery import Celery

from modbackport import storage
from modbackport.config import REDIS_URL, UPLOAD_LIMIT
from modbackport.db import Session, now
from modbackport.jobs import event, retry, transition
from modbackport.models import Job, Report, Upload
from modbackport.modrinth import lookup
from modcontracts.report import CompatibilityReport, InputEvidence
from modcontracts.source_report import SourceCompatibilityReport
from .archive import InvalidArchive
from .reporting import build_report
from .sandbox import inspect, inspect_source

log = logging.getLogger(__name__)
app = Celery("modbackport", broker=REDIS_URL)
app.conf.update(
    task_serializer="json", accept_content=["json"], task_ignore_result=True,
    task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
    task_time_limit=85, broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 120, "socket_connect_timeout": 3, "socket_timeout": 5},
)


@dataclass(frozen=True)
class Claim:
    upload_id: UUID
    object_key: str
    input: InputEvidence
    project: str | None
    hash_consent: bool


def claim(job_id: UUID, attempt: int) -> Claim | None:
    with Session.begin() as db:
        assigned = db.get(Job, job_id)
        if assigned is None:
            return None
        upload = db.get(Upload, assigned.upload_id, with_for_update={"read": True})
        job = db.get(Job, job_id, with_for_update=True, populate_existing=True)
        if not upload or upload.state != "ready" or upload.expires_at <= now() or not job:
            return None
        if job.status not in ("queued", "retrying") or job.attempt + 1 != attempt:
            return None
        job.attempt = attempt
        transition(job, "running", "reading_source" if upload.filename.lower().endswith(".zip") else "inspecting_archive")
        event(db, job, "inspection_started", "Inspection worker claimed the job.")
        return Claim(upload.id, upload.object_key, InputEvidence(filename=upload.filename, size=upload.size, sha256=upload.sha256), job.project, job.hash_consent)


def update_job(job_id: UUID, attempt: int, upload_id: UUID, *, result: CompatibilityReport | SourceCompatibilityReport | None = None, invalid: str | None = None, transient: bool = False) -> bool:
    with Session.begin() as db:
        upload = db.get(Upload, upload_id, with_for_update={"read": True})
        if not upload or upload.state != "ready" or upload.expires_at <= now():
            return False
        job = db.get(Job, job_id, with_for_update=True)
        if not job or job.status != "running" or job.attempt != attempt or not job.lease_until or job.lease_until <= now():
            return False
        if result:
            db.add(Report(job_id=job.id, schema_version=1, payload=result.model_dump(mode="json")))
            transition(job, "completed", "finished")
            event(db, job, "report_ready", "Compatibility report is available.")
        elif invalid:
            transition(job, "failed", "finished", invalid)
            event(db, job, invalid, "The archive did not pass inspection validation.", "error")
        elif transient:
            retry(db, job, "inspection_service_unavailable")
        else:
            job.stage = "checking_modrinth"
            job.updated_at = now()
            event(db, job, "checking_modrinth", "Archive inspected. Resolving release availability.")
        return True


def read_input(claimed: Claim) -> bytes:
    response = storage.client().get_object(Bucket=storage.BUCKET, Key=claimed.object_key)
    stream = response["Body"]
    try:
        data = stream.read(UPLOAD_LIMIT + 1)
    finally:
        stream.close()
    if len(data) != claimed.input.size or sha256(data).hexdigest() != claimed.input.sha256:
        raise RuntimeError("storage_integrity_error")
    return data


@app.task(name="modbackport.inspect")
def run(job_id: str, attempt: int) -> None:
    identifier = UUID(job_id)
    claimed = claim(identifier, attempt)
    if claimed is None:
        return
    try:
        data = read_input(claimed)
        if claimed.input.filename.lower().endswith(".zip"):
            analysis = inspect_source(data)
            result = SourceCompatibilityReport(input_evidence=claimed.input, source_analysis=analysis)
            update_job(identifier, attempt, claimed.upload_id, result=result)
            return
        metadata = inspect(data)
        if not update_job(identifier, attempt, claimed.upload_id):
            return
        file_hash = sha512(data).hexdigest() if claimed.hash_consent and not claimed.project else None
        result = build_report(claimed.input, metadata, lookup(claimed.project, file_hash))
        update_job(identifier, attempt, claimed.upload_id, result=result)
    except InvalidArchive as error:
        update_job(identifier, attempt, claimed.upload_id, invalid=str(error))
    except Exception as error:
        log.warning("inspection_attempt_failed job_id=%s attempt=%s error_type=%s", identifier, attempt, type(error).__name__)
        update_job(identifier, attempt, claimed.upload_id, transient=True)
