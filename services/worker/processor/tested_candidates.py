"""Reuse a candidate the same owner tested for an identical original JAR."""
from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import sys
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, select

from modbackport import storage
from modbackport.db import Session, now
from modbackport.jobs import event
from modbackport.models import Job, Report, Upload
from modcontracts.report import CandidateArtifact, CompatibilityReport, InputEvidence, Lookup, Metadata
from .archive import InvalidArchive, inspect
from .candidate_builder import CANDIDATE_CAP
from .reporting import build_report


def find_tested_candidate(owner: UUID, original_sha256: str) -> tuple[bytes, datetime] | None:
    with Session() as db:
        matching = db.execute(select(Upload.id, Report.payload).join(Job, Job.upload_id == Upload.id).join(
            Report, Report.job_id == Job.id,
        ).where(
            Upload.owner_id == owner, Upload.sha256 == original_sha256, Upload.state == "ready", Upload.expires_at > now(),
            func.lower(Upload.filename).endswith(".jar"), Job.build_requested.is_(True),
            Report.payload["verification"]["game_test"].astext.in_(("passed", "failed")),
        ).order_by(Job.updated_at.desc(), Job.id.desc()).limit(1).with_for_update(of=Upload, read=True)).first()
        if matching is None:
            return None
        upload_id, payload = matching
        report = CompatibilityReport.model_validate(payload)
        artifact = report.candidate
        if (report.verification.build != "passed" or report.verification.game_test != "passed"
                or artifact is None or report.game_test_recorded_at is None):
            return None
        try:
            stream = storage.client().get_object(Bucket=storage.BUCKET, Key=storage.candidate_key(upload_id))["Body"]
            try:
                data = stream.read(CANDIDATE_CAP + 1)
            finally:
                stream.close()
        except ClientError as error:
            if error.response["Error"]["Code"] in {"404", "NoSuchKey"}:
                return None
            raise
        if len(data) > CANDIDATE_CAP or len(data) != artifact.size or sha256(data).hexdigest() != artifact.sha256:
            raise RuntimeError("tested_candidate_integrity_error")
        return data, report.game_test_recorded_at


def register_tested_candidate(job_id: UUID, original_digest: str, candidate_digest: str, data: bytes) -> None:
    digest = sha256(data).hexdigest()
    if len(data) > CANDIDATE_CAP or digest != candidate_digest:
        raise ValueError("The candidate must fit the build size limit and match its tested SHA-256.")
    metadata = Metadata.model_validate(inspect(data))
    if metadata.loader != "forge" or metadata.java_evidence != "headers_within_java_16":
        raise ValueError("The candidate must be a Forge JAR with Java 16-compatible classes.")
    target_report = build_report(InputEvidence(filename="tested.jar", size=len(data), sha256=digest), metadata, Lookup(status="identity_unknown"))
    if any(finding.severity == "error" for finding in target_report.findings):
        raise ValueError("The candidate declares a requirement that excludes the target.")
    with Session.begin() as db:
        job = db.get(Job, job_id)
        if job is None:
            raise ValueError("The original inspection does not exist.")
        upload = db.get(Upload, job.upload_id, with_for_update=True)
        job = db.get(Job, job_id, with_for_update=True, populate_existing=True)
        if (not upload or not job or upload.sha256 != original_digest or not upload.filename.lower().endswith(".jar")
                or upload.state != "ready" or upload.expires_at <= now() or job.status != "completed"):
            raise ValueError("Use a completed, active JAR inspection matching the original SHA-256.")
        stored = db.get(Report, job_id)
        if stored is None:
            raise ValueError("The original inspection has no report.")
        report = CompatibilityReport.model_validate(stored.payload)
        original_ids = {mod.id for mod in report.metadata.mods}
        if not original_ids or {mod.id for mod in metadata.mods} != original_ids:
            raise ValueError("The tested candidate's mod IDs must match the original JAR.")
        if report.candidate is not None and report.candidate.sha256 != digest:
            raise ValueError("This inspection already has a different candidate.")
        storage.put(storage.candidate_key(upload.id), BytesIO(data), len(data))
        report.candidate = CandidateArtifact(size=len(data), sha256=digest)
        report.build_detail = "The private backport was built for Forge 1.17.1 and tested by you."
        report.verification.build = "passed"
        report.verification.game_test = "passed"
        report.game_test_recorded_at = now()
        stored.payload = report.model_dump(mode="json")
        job.build_requested = True
        job.updated_at = now()
        event(db, job, "tested_candidate_registered", "Your tested Forge 1.17.1 backport is available to download.")


def cli() -> None:
    parser = ArgumentParser(description="Attach an owner-tested candidate to its private JAR inspection. Read the candidate from stdin.")
    parser.add_argument("inspection", type=UUID)
    parser.add_argument("original_sha256")
    parser.add_argument("candidate_sha256")
    args = parser.parse_args()
    try:
        register_tested_candidate(args.inspection, args.original_sha256, args.candidate_sha256, sys.stdin.buffer.read(CANDIDATE_CAP + 1))
    except (ValueError, InvalidArchive, BotoCoreError, ClientError) as error:
        parser.exit(1, f"Could not attach tested candidate: {error}\n")
    print("Tested candidate attached to its private inspection.")


if __name__ == "__main__":
    cli()
