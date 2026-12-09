from datetime import timedelta
from hashlib import sha256
from io import BytesIO
import re
from typing import BinaryIO, Literal
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, tuple_
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException

from modcontracts.report import CompatibilityReport, GameTestStatus
from modcontracts.source_report import SourceCompatibilityReport
from processor.candidate_builder import CANDIDATE_CAP
from processor.source_recovery import RECOVERY_CAP
from . import storage
from .auth import Owner, origin, rate_limit
from .config import RETENTION_DAYS, SOURCE_ANALYSIS_ENABLED, SOURCE_BUILD_ENABLED, SOURCE_COMPILE_ENABLED, SOURCE_RECOVERY_ENABLED, UPLOAD_LIMIT
from .db import Session, now
from .errors import ApiError
from .jobs import EventView, JobPage, JobView, event
from .models import Event, Job, Outbox, Report, Upload

router = APIRouter()
PROJECT = re.compile(r"[A-Za-z0-9_-]{1,64}")
MULTIPART_LIMIT = UPLOAD_LIMIT + 65536


class JobCreated(BaseModel):
    id: UUID
    upload_id: UUID


class GameTestUpdate(BaseModel):
    candidate_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", min_length=64, max_length=64)
    status: GameTestStatus


class SourceBuildReview(BaseModel):
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", min_length=64, max_length=64)
    reviewed: Literal[True]


def missing() -> ApiError:
    return ApiError(404, "not_found", "The requested resource was not found.")


def intake(
    owner: UUID, filename: str, stream: BinaryIO, project: str | None, consent: bool, compile_requested: bool = False,
    build_requested: bool = False, recovery_requested: bool = False, *, derived_from: UUID | None = None,
    adaptation_requested: bool = False, automatic_backport: bool = False,
) -> JobCreated:
    filename = re.sub(r"[\x00-\x1f\x7f]", "", filename.replace("\\", "/").rsplit("/", 1)[-1])[-255:]
    source_upload = filename.lower().endswith(".zip")
    if source_upload and not SOURCE_ANALYSIS_ENABLED:
        raise ApiError(503, "source_analysis_unavailable", "Source ZIP analysis is unavailable on this installation.")
    if source_upload and consent:
        raise ApiError(422, "source_lookup_unsupported", "Source ZIPs do not support Modrinth file-hash lookups.")
    if automatic_backport:
        if source_upload or compile_requested or build_requested or recovery_requested:
            raise ApiError(422, "backport_requires_jar", "Start an automatic backport with a single mod JAR.")
        if not (SOURCE_ANALYSIS_ENABLED and SOURCE_BUILD_ENABLED and SOURCE_RECOVERY_ENABLED):
            raise ApiError(503, "backport_unavailable", "Automatic JAR backports are unavailable on this installation.")
        build_requested = recovery_requested = adaptation_requested = True
    if compile_requested and not source_upload:
        raise ApiError(422, "compile_requires_source", "The Java compile check requires a source ZIP.")
    if compile_requested and not SOURCE_COMPILE_ENABLED:
        raise ApiError(503, "source_compile_unavailable", "The Java compile check is unavailable on this installation.")
    if build_requested and not (source_upload or automatic_backport):
        raise ApiError(422, "build_requires_source", "A candidate build requires a reviewed source ZIP.")
    if build_requested and compile_requested:
        raise ApiError(422, "choose_build_or_compile", "Choose a Java compile check or a candidate build.")
    if build_requested and not SOURCE_BUILD_ENABLED:
        raise ApiError(503, "source_build_unavailable", "Candidate builds are unavailable on this installation.")
    if recovery_requested and source_upload:
        raise ApiError(422, "recovery_requires_jar", "Source recovery requires a mod JAR.")
    if recovery_requested and not SOURCE_RECOVERY_ENABLED:
        raise ApiError(503, "source_recovery_unavailable", "Source recovery is unavailable on this installation.")
    if not (source_upload or filename.lower().endswith(".jar")) or stream.read(4) != b"PK\x03\x04":
        raise ApiError(415, "unsupported_archive", "Choose a JAR or source ZIP containing at least one entry.")
    stream.seek(0)
    size = 0
    digest = sha256()
    while block := stream.read(1024 * 1024):
        size += len(block)
        if size > UPLOAD_LIMIT:
            raise ApiError(413, "upload_too_large", "The archive exceeds the upload limit.")
        digest.update(block)
    stream.seek(0)
    upload_id = uuid4()
    key = f"uploads/{upload_id}"
    with Session.begin() as db:
        db.add(Upload(id=upload_id, owner_id=owner, object_key=key, filename=filename, size=size, sha256=digest.hexdigest(), state="staged", expires_at=now() + timedelta(hours=1)))
    try:
        storage.put(key, stream, size, media_type="application/zip" if source_upload else "application/java-archive")
    except (BotoCoreError, ClientError):
        raise ApiError(503, "storage_unavailable", "The private upload could not be stored. Try again shortly.") from None
    with Session.begin() as db:
        if derived_from is not None:
            _, original = owned(db, owner, derived_from, lock_upload=True)
            if original.expires_at <= now():
                raise missing()
        upload = db.get(Upload, upload_id, with_for_update=True)
        if upload is None or upload.state != "staged":
            raise ApiError(409, "upload_expired", "The upload session expired.")
        upload.state = "ready"
        upload.expires_at = now() + timedelta(days=RETENTION_DAYS)
        job = Job(
            owner_id=owner, upload_id=upload_id, project=project, hash_consent=consent, compile_requested=compile_requested,
            build_requested=build_requested, recovery_requested=recovery_requested, adaptation_requested=adaptation_requested,
        )
        db.add(job)
        db.flush()
        db.add(Outbox(job_id=job.id))
        event(db, job, "queued", "Private upload stored and inspection queued.")
        return JobCreated(id=job.id, upload_id=upload_id)


class LimitMultipart:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/v1/inspections" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        total = 0

        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > MULTIPART_LIMIT:
                scope.setdefault("state", {})["upload_limit_reached"] = True
                raise MultiPartException("Upload limit reached")
            return message

        await self.app(scope, limited_receive, send)


@router.post("/inspections", status_code=202, dependencies=[Depends(origin)], openapi_extra={
    "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {"type": "object", "required": ["jar"], "properties": {
        "jar": {"type": "string", "format": "binary"}, "project": {"type": "string"}, "hash_consent": {"type": "boolean"}, "compile_check": {"type": "boolean"}, "build_reviewed": {"type": "boolean"}, "recovery_approved": {"type": "boolean"}, "automatic_backport": {"type": "boolean"},
    }}}}}
})
async def create(request: Request, owner: Owner) -> JobCreated:
    await run_in_threadpool(rate_limit, "upload", str(owner.id), 10)
    length = request.headers.get("content-length", "")
    if length.isdigit() and len(length) < 20 and int(length) > MULTIPART_LIMIT:
        raise ApiError(413, "upload_too_large", "The upload exceeds the request limit.")
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        raise ApiError(415, "unsupported_media", "Send a multipart archive upload.")
    try:
        async with request.form(max_files=1, max_fields=6, max_part_size=256) as form:
            jar, project, consent = form.get("jar"), form.get("project") or None, form.get("hash_consent", "false")
            if not isinstance(jar, UploadFile) or not jar.filename:
                raise ApiError(422, "missing_jar", "Select a JAR or source ZIP.")
            if project is not None and (not isinstance(project, str) or not PROJECT.fullmatch(project)):
                raise ApiError(422, "invalid_project", "Enter a Modrinth project ID or slug.")
            if consent not in ("true", "false"):
                raise ApiError(422, "invalid_consent", "Choose whether to allow hash lookup.")
            compile_check = form.get("compile_check", "false")
            if compile_check not in ("true", "false"):
                raise ApiError(422, "invalid_compile_check", "Choose whether to check Java compilation.")
            build_reviewed = form.get("build_reviewed", "false")
            if build_reviewed not in ("true", "false"):
                raise ApiError(422, "invalid_build_review", "Confirm that you reviewed the exact ZIP and checked its licence and official releases.")
            recovery_approved = form.get("recovery_approved", "false")
            if recovery_approved not in ("true", "false"):
                raise ApiError(422, "invalid_recovery_approval", "Choose whether to recover source from the JAR.")
            automatic_backport = form.get("automatic_backport", "false")
            if automatic_backport not in ("true", "false"):
                raise ApiError(422, "invalid_backport_mode", "Choose whether to start an automatic JAR backport.")
            return await run_in_threadpool(
                intake, owner.id, jar.filename, jar.file, project, consent == "true", compile_check == "true", build_reviewed == "true", recovery_approved == "true",
                automatic_backport=automatic_backport == "true",
            )
    except Exception:
        if getattr(request.state, "upload_limit_reached", False):
            raise ApiError(413, "upload_too_large", "The upload exceeds the request limit.") from None
        raise


def visible(owner: UUID):
    return select(Job, Upload).join(Upload, Job.upload_id == Upload.id).where(Job.owner_id == owner, Upload.state == "ready", Upload.expires_at > now())


def owned(db, owner: UUID, job_id: UUID, *, lock_upload: bool = False) -> tuple[Job, Upload]:
    query = visible(owner).where(Job.id == job_id)
    if lock_upload:
        query = query.with_for_update(of=Upload)
    row = db.execute(query).one_or_none()
    if row is None:
        raise missing()
    return tuple(row)


def view(job: Job, upload: Upload) -> JobView:
    return JobView(id=job.id, upload_id=job.upload_id, filename=upload.filename, status=job.status, stage=job.stage, attempt=job.attempt, error_code=job.error_code, created_at=job.created_at, updated_at=job.updated_at)


@router.get("/inspections")
def history(owner: Owner, cursor: UUID | None = None, limit: int = Query(20, ge=1, le=100)) -> JobPage:
    with Session() as db:
        query = visible(owner.id)
        if cursor:
            previous, _ = owned(db, owner.id, cursor)
            query = query.where(tuple_(Job.created_at, Job.id) < (previous.created_at, previous.id))
        rows = db.execute(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(limit + 1)).all()
        return JobPage(items=[view(*row) for row in rows[:limit]], next_cursor=rows[limit - 1][0].id if len(rows) > limit else None)


@router.get("/inspections/{job_id}")
def status(job_id: UUID, owner: Owner) -> JobView:
    with Session() as db:
        return view(*owned(db, owner.id, job_id))


@router.get("/inspections/{job_id}/events")
def events(job_id: UUID, owner: Owner, after: int = Query(0, ge=0)) -> list[EventView]:
    with Session() as db:
        owned(db, owner.id, job_id)
        rows = db.scalars(select(Event).where(Event.job_id == job_id, Event.sequence > after).order_by(Event.sequence).limit(100))
        return [EventView.model_validate(row, from_attributes=True) for row in rows]


@router.get("/inspections/{job_id}/report")
def report(job_id: UUID, owner: Owner) -> CompatibilityReport | SourceCompatibilityReport:
    with Session() as db:
        _, upload = owned(db, owner.id, job_id)
        stored = db.get(Report, job_id)
        if stored is None:
            raise ApiError(409, "report_unavailable", "This inspection has no report available.")
        return parse_report(upload, stored)


def parse_report(upload: Upload, stored: Report) -> CompatibilityReport | SourceCompatibilityReport:
    model = SourceCompatibilityReport if upload.filename.lower().endswith(".zip") else CompatibilityReport
    return model.model_validate(stored.payload)


@router.get("/inspections/{job_id}/candidate", response_class=Response, responses={
    200: {"content": {"application/java-archive": {"schema": {"type": "string", "format": "binary"}}}},
})
def download_candidate(job_id: UUID, owner: Owner) -> Response:
    with Session() as db:
        job, upload = owned(db, owner.id, job_id)
        stored = db.get(Report, job.id)
        if not job.build_requested or stored is None:
            raise missing()
        result = parse_report(upload, stored)
        if result.verification.build != "passed" or result.candidate is None:
            raise missing()
        key = storage.candidate_key(upload.id)
    rate_limit("candidate-download", str(owner.id), 30)
    data = read_artifact(key, result.candidate.size, result.candidate.sha256, CANDIDATE_CAP)
    return Response(data, media_type="application/java-archive", headers={
        "Content-Disposition": 'attachment; filename="modbackport-forge-1.17.1-candidate.jar"',
        "X-Content-Type-Options": "nosniff",
    })


def read_recovered_source(db, job: Job, upload: Upload) -> bytes:
    stored = db.get(Report, job.id)
    if not job.recovery_requested or stored is None:
        raise missing()
    recovered = CompatibilityReport.model_validate(stored.payload).recovered_source
    if recovered is None:
        raise missing()
    return read_artifact(
        storage.recovery_key(upload.id), recovered.size, recovered.sha256, RECOVERY_CAP,
        code="recovered_source_unavailable", label="recovered source ZIP",
    )


@router.get("/inspections/{job_id}/recovered-source", response_class=Response, responses={
    200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}},
})
def download_recovered_source(job_id: UUID, owner: Owner) -> Response:
    with Session() as db:
        job, upload = owned(db, owner.id, job_id)
        rate_limit("recovered-source-download", str(owner.id), 30)
        data = read_recovered_source(db, job, upload)
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="modbackport-recovered-source.zip"',
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/inspections/{job_id}/recovered-source/analysis", status_code=202, dependencies=[Depends(origin)])
def analyze_recovered_source(job_id: UUID, owner: Owner) -> JobCreated:
    with Session() as db:
        job, upload = owned(db, owner.id, job_id)
        if not SOURCE_ANALYSIS_ENABLED:
            raise ApiError(503, "source_analysis_unavailable", "Source ZIP analysis is unavailable on this installation.")
        rate_limit("upload", str(owner.id), 10)
        data = read_recovered_source(db, job, upload)
        suffix = "-recovered-source.zip"
        filename = upload.filename[:-4][:255 - len(suffix)] + suffix
        project = job.project
    return intake(owner.id, filename, BytesIO(data), project, consent=False, derived_from=job_id)


def completed_source(db, owner_id: UUID, job_id: UUID) -> tuple[Job, Upload, Report]:
    job, upload = owned(db, owner_id, job_id)
    if not upload.filename.lower().endswith(".zip"):
        raise missing()
    stored = db.get(Report, job.id)
    if job.status != "completed" or stored is None:
        raise ApiError(409, "report_unavailable", "Wait for a completed source analysis before reviewing this ZIP.")
    return job, upload, stored


@router.get("/inspections/{job_id}/source", response_class=Response, responses={
    200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}},
})
def download_source(job_id: UUID, owner: Owner) -> Response:
    with Session() as db:
        _, upload, _ = completed_source(db, owner.id, job_id)
        key, size, digest = upload.object_key, upload.size, upload.sha256
    rate_limit("source-download", str(owner.id), 30)
    data = read_artifact(key, size, digest, UPLOAD_LIMIT, code="source_zip_unavailable", label="source ZIP")
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="modbackport-reviewed-source.zip"',
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/inspections/{job_id}/source/build", status_code=202, dependencies=[Depends(origin)])
def build_reviewed_source(job_id: UUID, review: SourceBuildReview, owner: Owner) -> JobCreated:
    with Session() as db:
        job, upload, stored = completed_source(db, owner.id, job_id)
        if not SOURCE_ANALYSIS_ENABLED or not SOURCE_BUILD_ENABLED:
            raise ApiError(503, "source_build_unavailable", "Candidate builds are unavailable on this installation.")
        if job.build_requested:
            raise ApiError(409, "build_already_requested", "Open the original source report to request another candidate.")
        adapted = SourceCompatibilityReport.model_validate(stored.payload).adapted_source if job.adaptation_requested else None
        filename, project = upload.filename, job.project
        key, size, digest = upload.object_key, upload.size, upload.sha256
        if adapted is not None:
            key, size, digest = storage.adaptation_key(upload.id), adapted.size, adapted.sha256
            suffix = "-adapted.zip"
            filename = filename[:-4][:255 - len(suffix)] + suffix
        if digest != review.source_sha256:
            raise ApiError(409, "source_changed", "Reload the report and review the current source ZIP.")
    rate_limit("upload", str(owner.id), 10)
    data = read_artifact(
        key, size, review.source_sha256, UPLOAD_LIMIT, code="source_zip_unavailable", label="source ZIP",
    )
    return intake(owner.id, filename, BytesIO(data), project, consent=False, build_requested=True, derived_from=job_id)


@router.post("/inspections/{job_id}/source/adapt", status_code=202, dependencies=[Depends(origin)])
def request_source_adaptation(job_id: UUID, review: SourceBuildReview, owner: Owner) -> JobCreated:
    with Session() as db:
        job, upload, _ = completed_source(db, owner.id, job_id)
        if not SOURCE_ANALYSIS_ENABLED:
            raise ApiError(503, "source_analysis_unavailable", "Source ZIP analysis is unavailable on this installation.")
        if job.adaptation_requested or job.build_requested:
            raise ApiError(409, "source_review_required", "Open the original source report to request adaptation.")
        if upload.sha256 != review.source_sha256:
            raise ApiError(409, "source_changed", "Reload the report and review the current source ZIP.")
        filename, project = upload.filename, job.project
        key, size = upload.object_key, upload.size
    rate_limit("upload", str(owner.id), 10)
    data = read_artifact(key, size, review.source_sha256, UPLOAD_LIMIT, code="source_zip_unavailable", label="source ZIP")
    suffix = "-adaptation.zip"
    filename = filename[:-4][:255 - len(suffix)] + suffix
    return intake(owner.id, filename, BytesIO(data), project, consent=False, adaptation_requested=True, derived_from=job_id)


@router.get("/inspections/{job_id}/source/adapted", response_class=Response, responses={
    200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}},
})
def download_adapted_source(job_id: UUID, owner: Owner) -> Response:
    with Session() as db:
        job, upload = owned(db, owner.id, job_id)
        stored = db.get(Report, job.id)
        adapted = parse_report(upload, stored).adapted_source if job.adaptation_requested and stored is not None else None
        if adapted is None:
            raise missing()
        key = storage.adaptation_key(upload.id)
    rate_limit("source-download", str(owner.id), 30)
    data = read_artifact(key, adapted.size, adapted.sha256, UPLOAD_LIMIT, code="source_zip_unavailable", label="adapted source ZIP")
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="modbackport-adapted-source.zip"',
        "X-Content-Type-Options": "nosniff",
    })


def read_artifact(
    key: str, size: int, digest: str, limit: int, *, code: str = "candidate_unavailable", label: str = "candidate",
) -> bytes:
    try:
        stream = storage.client().get_object(Bucket=storage.BUCKET, Key=key)["Body"]
        try:
            data = stream.read(limit + 1)
        finally:
            stream.close()
        if len(data) > limit or len(data) != size or sha256(data).hexdigest() != digest:
            raise ValueError("artifact_integrity")
    except (BotoCoreError, ClientError, ValueError, OSError):
        raise ApiError(503, code, f"The private {label} could not be downloaded. Try again shortly.") from None
    return data


@router.post("/inspections/{job_id}/game-test", dependencies=[Depends(origin)])
def record_game_test(job_id: UUID, update: GameTestUpdate, owner: Owner) -> CompatibilityReport | SourceCompatibilityReport:
    with Session.begin() as db:
        job, upload = owned(db, owner.id, job_id, lock_upload=True)
        if upload.expires_at <= now() or not job.build_requested:
            raise missing()
        stored = db.get(Report, job.id)
        if stored is None:
            raise missing()
        result = parse_report(upload, stored)
        if result.verification.build != "passed" or result.candidate is None:
            raise missing()
        if result.candidate.sha256 != update.candidate_sha256:
            raise ApiError(409, "candidate_changed", "Reload the report and check which candidate you tested.")
        if result.verification.game_test != update.status:
            result.verification.game_test = update.status
            result.game_test_recorded_at = now() if update.status != "not_run" else None
            stored.payload = result.model_dump(mode="json")
            job.updated_at = now()
        return result


@router.delete("/uploads/{upload_id}", status_code=202, dependencies=[Depends(origin)])
def remove(upload_id: UUID, owner: Owner) -> None:
    with Session.begin() as db:
        upload = db.scalar(select(Upload).where(Upload.id == upload_id, Upload.owner_id == owner.id).with_for_update())
        if upload is None:
            raise missing()
        upload.state = "deleting"
        upload.expires_at = now()
