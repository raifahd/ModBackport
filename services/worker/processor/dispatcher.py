import logging
from datetime import timedelta
from time import sleep

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DatabaseSession

from modbackport import storage
from modbackport.db import Session, now
from modbackport.jobs import retry
from modbackport.models import Job, LoginSession, Outbox, Upload
from .tasks import app

log = logging.getLogger(__name__)


def dispatch_pending(db: DatabaseSession) -> None:
    rows = db.scalars(select(Outbox).where(Outbox.next_attempt <= now(), Outbox.sent_at.is_(None)).order_by(Outbox.next_attempt).limit(8).with_for_update(skip_locked=True)).all()
    for row in rows:
        job = db.get(Job, row.job_id)
        if job is None or job.status not in ("queued", "retrying"):
            row.sent_at = now()
            continue
        row.attempts += 1
        try:
            app.send_task(
                "modbackport.inspect", args=[str(row.job_id), job.attempt + 1], retry=False,
                time_limit=(900 if job.build_requested else 680) if job.recovery_requested else None,
            )
        except Exception as error:
            log.warning("dispatch_failed job_id=%s error_type=%s", row.job_id, type(error).__name__)
            row.next_attempt = now() + timedelta(seconds=min(60, 2 ** min(row.attempts, 6)))
        else:
            row.sent_at = now()


def dispatch() -> None:
    with Session.begin() as db:
        dispatch_pending(db)


def recover() -> None:
    with Session.begin() as db:
        expired = db.scalars(select(Job).where(Job.status == "running", Job.lease_until <= now()).limit(20).with_for_update(skip_locked=True)).all()
        for job in expired:
            retry(db, job, "worker_lease_expired")
        # Republish durable work if an acknowledged broker write disappears before a worker claims it.
        waiting = db.scalars(select(Outbox).join(Job).where(
            Job.status.in_(("queued", "retrying")), Outbox.sent_at < now() - timedelta(minutes=3),
            Outbox.sent_at >= Job.updated_at,
        ).limit(20).with_for_update(of=Outbox, skip_locked=True)).all()
        for row in waiting:
            row.sent_at = None
            row.next_attempt = now()


def clean_expired() -> None:
    with Session.begin() as db:
        db.execute(delete(LoginSession).where(LoginSession.expires_at <= now()))
        candidates = db.scalars(select(Upload).where(Upload.expires_at <= now()).order_by(Upload.expires_at).limit(10).with_for_update(skip_locked=True)).all()
        cleanup = []
        for upload in candidates:
            upload.state = "deleting"
            jobs = db.execute(select(Job.build_requested, Job.recovery_requested, Job.adaptation_requested).where(Job.upload_id == upload.id)).all()
            cleanup.append((
                upload, any(row.build_requested for row in jobs), any(row.recovery_requested for row in jobs),
                any(row.adaptation_requested for row in jobs),
            ))
    for candidate, had_build, had_recovery, had_adaptation in cleanup:
        try:
            if had_build:
                storage.delete(storage.candidate_key(candidate.id))
            if had_recovery:
                storage.delete(storage.recovery_key(candidate.id))
            if had_adaptation:
                storage.delete(storage.adaptation_key(candidate.id))
            storage.delete(candidate.object_key)
        except Exception as error:
            log.warning("cleanup_failed upload_id=%s error_type=%s", candidate.id, type(error).__name__)
            continue
        with Session.begin() as db:
            db.execute(delete(Upload).where(Upload.id == candidate.id, Upload.state == "deleting"))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cycle = 0
    while True:
        operations = [dispatch, recover]
        if cycle % 15 == 0:
            operations.append(clean_expired)
        for operation in operations:
            try:
                operation()
            except Exception as error:
                log.error("dispatcher_cycle_failed operation=%s error_type=%s", operation.__name__, type(error).__name__)
        cycle += 1
        sleep(2)


if __name__ == "__main__":
    main()
