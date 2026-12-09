import logging
from dataclasses import dataclass
from hashlib import sha256, sha512
from io import BytesIO
from uuid import UUID

from celery import Celery

from modbackport import storage
from modbackport.config import REDIS_URL, SOURCE_BUILD_ENABLED, SOURCE_COMPILE_ENABLED, SOURCE_RECOVERY_ENABLED, UPLOAD_LIMIT
from modbackport.db import Session, now
from modbackport.jobs import event, retry, transition
from modbackport.models import Job, Report, Upload
from modbackport.modrinth import lookup
from modcontracts.report import AdaptedSource, BuildReport, CandidateArtifact, CompatibilityReport, InputEvidence, RecoveredSource
from modcontracts.source_report import SourceCompatibilityReport, SourceCompileResult
from .archive import InvalidArchive
from .reporting import build_report, build_source_report
from .sandbox import adapt_source, build_candidate, compile_source, inspect, inspect_source, recover_source
from .tested_candidates import find_tested_candidate

log = logging.getLogger(__name__)
app = Celery("modbackport", broker=REDIS_URL)
app.conf.update(
    task_serializer="json", accept_content=["json"], task_ignore_result=True,
    task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
    task_time_limit=250, broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 1200, "socket_connect_timeout": 3, "socket_timeout": 5},
)


@dataclass(frozen=True)
class Claim:
    upload_id: UUID
    owner_id: UUID
    object_key: str
    input: InputEvidence
    project: str | None
    hash_consent: bool
    compile_requested: bool
    build_requested: bool
    recovery_requested: bool
    adaptation_requested: bool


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
        return Claim(
            upload_id=upload.id,
            owner_id=job.owner_id,
            object_key=upload.object_key,
            input=InputEvidence(filename=upload.filename, size=upload.size, sha256=upload.sha256),
            project=job.project,
            hash_consent=job.hash_consent,
            compile_requested=job.compile_requested,
            build_requested=job.build_requested,
            recovery_requested=job.recovery_requested,
            adaptation_requested=job.adaptation_requested,
        )


def update_job(
    job_id: UUID,
    attempt: int,
    upload_id: UUID,
    *,
    result: CompatibilityReport | SourceCompatibilityReport | None = None,
    invalid: str | None = None,
    transient: bool = False,
    compiling: bool = False,
    building: bool = False,
    candidate: bytes | None = None,
    recovering: bool = False,
    recovered: bytes | None = None,
    adapting: bool = False,
    adapted: bytes | None = None,
) -> bool:
    with Session.begin() as db:
        upload = db.get(Upload, upload_id, with_for_update={"read": True})
        if not upload or upload.state != "ready" or upload.expires_at <= now():
            return False
        job = db.get(Job, job_id, with_for_update=True)
        if not job or job.status != "running" or job.attempt != attempt or not job.lease_until or job.lease_until <= now():
            return False
        if result:
            if candidate is not None:
                storage.put(storage.candidate_key(upload.id), BytesIO(candidate), len(candidate))
            if recovered is not None:
                storage.put(storage.recovery_key(upload.id), BytesIO(recovered), len(recovered), media_type="application/zip")
            if adapted is not None:
                storage.put(storage.adaptation_key(upload.id), BytesIO(adapted), len(adapted), media_type="application/zip")
            db.add(Report(job_id=job.id, schema_version=1, payload=result.model_dump(mode="json")))
            transition(job, "completed", "finished")
            event(db, job, "report_ready", "Compatibility report is available.")
        elif invalid:
            transition(job, "failed", "finished", invalid)
            event(db, job, invalid, "The archive did not pass inspection validation.", "error")
        elif transient:
            retry(db, job, "inspection_service_unavailable")
        elif recovering:
            transition(job, "running", "recovering_source", lease_seconds=560)
            event(db, job, "recovering_source", "Recovering source in an isolated container.")
        elif building:
            transition(job, "running", "building_candidate")
            event(db, job, "building_candidate", "Building a candidate mod in an isolated container.")
        elif compiling:
            transition(job, "running", "checking_compilation")
            event(db, job, "checking_compilation", "Checking Java compilation in an isolated container.")
        elif adapting:
            transition(job, "running", "adapting_source")
            event(db, job, "adapting_source", "Applying supported source changes in an isolated container.")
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


def skipped_compile(detail: str) -> SourceCompileResult:
    return SourceCompileResult(status="not_run", detail=detail, files=0, errors=0, diagnostics=[])


def build_blocker(report: SourceCompatibilityReport) -> str | None:
    if not SOURCE_BUILD_ENABLED:
        return "Candidate builds are disabled on this installation."
    return source_work_blocker(report)


def source_work_blocker(report: SourceCompatibilityReport) -> str | None:
    release = report.official_release_lookup
    if release is not None:
        if release.status == "found":
            return "The selected project lists a Forge 1.17.1 release or prerelease. Review that download first."
        if release.status != "not_found_on_modrinth":
            return "The selected Modrinth release check did not finish successfully. Check the project and try again."
    if any(item.code in {"source_loader_migration", "source_loader_multiple"} for item in report.source_analysis.findings):
        return "Select a ZIP containing only the Forge project or module."
    return None


def recovery_blocker(report: CompatibilityReport, project_checked: bool) -> str | None:
    if not SOURCE_RECOVERY_ENABLED:
        return "Source recovery is disabled on this installation."
    if report.official_release_lookup.status == "found":
        return "Review the listed Forge 1.17.1 releases before recovering the source."
    if project_checked and report.official_release_lookup.status != "not_found_on_modrinth":
        return "The Modrinth release check did not finish successfully. Check the project and try again."
    return None


def apply_supported_changes(data: bytes, result: BuildReport, job_id: UUID) -> bytes | None:
    try:
        changes, proposed = adapt_source(data)
        if proposed is None:
            result.adaptation_detail = "The current rules found no supported changes."
        elif len(proposed) > UPLOAD_LIMIT:
            result.adaptation_detail = "The adapted ZIP exceeds this installation's upload limit."
        else:
            result.adapted_source = AdaptedSource(
                size=len(proposed), sha256=sha256(proposed).hexdigest(), changes=changes.changes,
            )
            return proposed
    except (InvalidArchive, OSError, ValueError, KeyError, RuntimeError) as error:
        log.warning("source_adaptation_unavailable job_id=%s error_type=%s", job_id, type(error).__name__)
        result.adaptation_detail = "The isolated source adaptation could not finish."
    return None


def try_build(data: bytes, result: BuildReport, job_id: UUID) -> bytes | None:
    try:
        state, detail, candidate = build_candidate(data)
        result.verification.build = state
        result.build_detail = detail
        if candidate is not None:
            result.candidate = CandidateArtifact(size=len(candidate), sha256=sha256(candidate).hexdigest())
        return candidate
    except (InvalidArchive, OSError, ValueError, KeyError, RuntimeError) as error:
        log.warning("candidate_build_unavailable job_id=%s error_type=%s", job_id, type(error).__name__)
        result.build_detail = "The isolated builder could not finish. Try again or contact the operator."
        return None


def backport_jar(data: bytes, claimed: Claim, identifier: UUID, attempt: int) -> None:
    metadata = inspect(data)
    if not update_job(identifier, attempt, claimed.upload_id):
        return
    file_hash = sha512(data).hexdigest() if claimed.hash_consent and not claimed.project else None
    result = build_report(claimed.input, metadata, lookup(claimed.project, file_hash))
    automatic = claimed.recovery_requested and claimed.build_requested and claimed.adaptation_requested
    recovered = adapted = candidate = None
    if claimed.recovery_requested:
        result.recovery_detail = recovery_blocker(result, bool(claimed.project or file_hash))
        if automatic and not SOURCE_BUILD_ENABLED:
            result.build_detail = "Candidate builds are disabled on this installation."
        elif automatic and result.recovery_detail is None:
            saved = find_tested_candidate(claimed.owner_id, claimed.input.sha256)
            if saved is not None:
                candidate, result.game_test_recorded_at = saved
                result.candidate = CandidateArtifact(size=len(candidate), sha256=sha256(candidate).hexdigest())
                result.build_detail = "Reused the private backport you tested for this exact upload."
                result.verification.build = result.verification.game_test = "passed"
                update_job(identifier, attempt, claimed.upload_id, result=result, candidate=candidate)
                return
        if result.recovery_detail is None:
            if not update_job(identifier, attempt, claimed.upload_id, recovering=True):
                return
            try:
                recovered = recover_source(data)
                result.recovered_source = RecoveredSource(size=len(recovered), sha256=sha256(recovered).hexdigest())
                result.recovery_detail = "Source recovery finished."
            except (InvalidArchive, OSError, ValueError, RuntimeError) as error:
                log.warning("source_recovery_failed job_id=%s error_type=%s", identifier, type(error).__name__)
                result.recovery_detail = (
                    "Source recovery hit the time limit." if str(error) == "decompilation_timeout"
                    else "Source recovery needs Java classes and a recognized mod manifest."
                    if str(error) == "mod_manifest_or_classes_missing"
                    else "The isolated recovery could not finish for this archive."
                )
    if automatic and SOURCE_BUILD_ENABLED:
        if recovered is None:
            result.build_detail = result.recovery_detail
        elif metadata.loader != "forge":
            result.build_detail = "This mod needs a Forge port. The automatic builder handles Forge Java archives."
        else:
            if not update_job(identifier, attempt, claimed.upload_id, adapting=True):
                return
            adapted = apply_supported_changes(recovered, result, identifier)
            if adapted is not None:
                result.adaptation_detail = "The build used the source with the changes shown below."
            if not update_job(identifier, attempt, claimed.upload_id, building=True):
                return
            candidate = try_build(adapted or recovered, result, identifier)
    update_job(identifier, attempt, claimed.upload_id, result=result, recovered=recovered, adapted=adapted, candidate=candidate)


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
            release = None
            if claimed.project:
                if not update_job(identifier, attempt, claimed.upload_id):
                    return
                release = lookup(claimed.project)
            result = build_source_report(claimed.input, analysis, release)
            adapted = None
            if claimed.adaptation_requested:
                result.adaptation_detail = source_work_blocker(result)
                if result.adaptation_detail is None:
                    if not update_job(identifier, attempt, claimed.upload_id, adapting=True):
                        return
                    adapted = apply_supported_changes(data, result, identifier)
                    if adapted is not None:
                        result.adaptation_detail = "Review the changed source before requesting a candidate build."
            if claimed.compile_requested:
                if not update_job(identifier, attempt, claimed.upload_id, compiling=True):
                    return
                if SOURCE_COMPILE_ENABLED and not any(
                    item.code in {"source_loader_migration", "source_loader_multiple"}
                    for item in result.source_analysis.findings
                ):
                    try:
                        result.compile_check = compile_source(data)
                    except (InvalidArchive, OSError, ValueError, KeyError, RuntimeError) as error:
                        log.warning("compile_check_unavailable job_id=%s error_type=%s", identifier, type(error).__name__)
                        result.compile_check = skipped_compile("The isolated Java compile check could not finish.")
                else:
                    result.compile_check = skipped_compile(
                        "The Java compile check is disabled on this installation." if not SOURCE_COMPILE_ENABLED
                        else "Select a source ZIP containing just the Forge project or module."
                    )
            candidate = None
            if claimed.build_requested:
                result.build_detail = build_blocker(result)
                if result.build_detail is None:
                    if not update_job(identifier, attempt, claimed.upload_id, building=True):
                        return
                    candidate = try_build(data, result, identifier)
            update_job(identifier, attempt, claimed.upload_id, result=result, candidate=candidate, adapted=adapted)
            return
        backport_jar(data, claimed, identifier, attempt)
    except InvalidArchive as error:
        update_job(identifier, attempt, claimed.upload_id, invalid=str(error))
    except Exception as error:
        log.warning("inspection_attempt_failed job_id=%s attempt=%s error_type=%s", identifier, attempt, type(error).__name__)
        update_job(identifier, attempt, claimed.upload_id, transient=True)
