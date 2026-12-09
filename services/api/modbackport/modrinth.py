import json
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Path, Request

from modcontracts.report import Download, Lookup, Version
from modcontracts.source_report import DependencyLookup, RangeMatch, SourceCompatibilityReport
from processor.candidate_builder import MOD_ID
from processor.version_ranges import includes_version
from .auth import Owner, rate_limit, remote
from .config import MODRINTH_BASE, MODRINTH_USER_AGENT
from .db import Session, now
from .errors import ApiError
from .inspections import PROJECT, missing, owned
from .models import Report

router = APIRouter()
MAX_RESPONSE = 2 * 1024 * 1024


class UpstreamError(Exception):
    def __init__(self, reason: str, retry_after: int | None = None):
        self.reason = reason
        self.retry_after = retry_after


def fetch(client: httpx.Client, path: str, params: dict[str, str] | None = None):
    with client.stream("GET", path, params=params) as response:
        if response.status_code == 404:
            return None
        if response.status_code == 429:
            delay = response.headers.get("Retry-After", "")
            raise UpstreamError("rate_limited", min(int(delay), 3600) if delay.isascii() and delay.isdigit() and len(delay) < 8 else None)
        response.raise_for_status()
        payload = bytearray()
        for chunk in response.iter_bytes(65536):
            payload.extend(chunk)
            if len(payload) > MAX_RESPONSE:
                raise UpstreamError("response_limit")
        return json.loads(payload)


def safe_url(value: str) -> bool:
    parsed = urlsplit(value)
    return parsed.scheme == "https" and parsed.hostname == "cdn.modrinth.com" and not parsed.username and not parsed.password and parsed.port in (None, 443)


def project_id(value: str) -> str:
    if not isinstance(value, str) or not PROJECT.fullmatch(value):
        raise TypeError("invalid_project_id")
    return value


def lookup(project: str | None = None, sha512: str | None = None, *, transport: httpx.BaseTransport | None = None) -> Lookup:
    if not project and not sha512:
        return Lookup(status="identity_unknown", reason="project_not_specified")
    checked_at = now()
    identity = None
    method = "user_selected" if project else "file_hash"
    try:
        with httpx.Client(base_url=MODRINTH_BASE.rstrip("/") + "/", headers={"User-Agent": MODRINTH_USER_AGENT}, timeout=5, transport=transport) as client:
            if not project:
                identity_data = fetch(client, f"version_file/{sha512}", {"algorithm": "sha512"})
                if identity_data is None:
                    return Lookup(status="identity_unknown", checked_at=checked_at, reason="hash_not_found")
                project = project_id(identity_data["project_id"])
            project_data = fetch(client, f"project/{project_id(project)}")
            if project_data is None:
                return Lookup(status="identity_unknown", checked_at=checked_at, reason="project_not_found")
            if project_data.get("project_type") != "mod":
                return Lookup(status="identity_unknown", checked_at=checked_at, reason="project_is_not_a_mod")
            identity = project_id(project_data["id"])
            rows = fetch(client, f"project/{identity}/version", {"loaders": '["forge"]', "game_versions": '["1.17.1"]'})
            if not isinstance(rows, list):
                raise TypeError("invalid_version_response")
            versions = []
            for row in rows:
                if row["project_id"] != identity or not isinstance(row["loaders"], list) or not isinstance(row["game_versions"], list):
                    continue
                if "forge" not in row["loaders"] or "1.17.1" not in row["game_versions"]:
                    continue
                version_id = project_id(row["id"])
                files = [
                    Download(filename=file["filename"][:255], url=file["url"], size=file["size"], primary=file["primary"], sha512=file.get("hashes", {}).get("sha512"))
                    for file in row["files"][:30] if safe_url(file["url"])
                ]
                versions.append(Version(id=version_id, number=row["version_number"][:255], channel=row["version_type"], url=f"https://modrinth.com/mod/{identity}/version/{version_id}", files=files))
            versions.sort(key=lambda version: version.channel != "release")
            return Lookup(status="found" if versions else "not_found_on_modrinth", match_method=method, project_id=identity, title=str(project_data["title"])[:255], checked_at=checked_at, versions=versions[:50])
    except UpstreamError as error:
        return Lookup(status="unavailable", project_id=identity, match_method=method if identity else None, checked_at=checked_at, reason=error.reason, retry_after=error.retry_after)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return Lookup(status="unavailable", project_id=identity, match_method=method if identity else None, checked_at=checked_at, reason="upstream_error")


@router.get("/modrinth/projects/{project}")
def public_lookup(project: str, request: Request) -> Lookup:
    if not PROJECT.fullmatch(project):
        raise ApiError(422, "invalid_project", "Enter a Modrinth project ID or slug.")
    rate_limit("modrinth-ip", remote(request), 40)
    result = lookup(project)
    if result.status == "unavailable":
        retry_headers = {"Retry-After": str(result.retry_after)} if result.retry_after is not None else None
        raise ApiError(503, result.reason or "upstream_error", "Modrinth is temporarily unavailable.", retry_headers)
    return result


@router.get("/inspections/{job_id}/dependencies/{mod_id}")
def dependency_lookup(
    job_id: UUID, project: str, request: Request, owner: Owner, mod_id: str = Path(pattern=MOD_ID.pattern),
) -> DependencyLookup:
    if not PROJECT.fullmatch(project):
        raise ApiError(422, "invalid_project", "Enter a Modrinth project ID or slug.")
    with Session() as db:
        job, upload = owned(db, owner.id, job_id)
        stored = db.get(Report, job.id)
        if stored is None or not upload.filename.lower().endswith(".zip"):
            raise missing()
        report = SourceCompatibilityReport.model_validate(stored.payload)
        dependency = next((item for item in report.forge_dependencies if item.mod_id == mod_id), None)
        if dependency is None:
            raise missing()

    release = public_lookup(project, request)
    matches: dict[str, RangeMatch] = {}
    for version in release.versions:
        checks = [includes_version(version_range, version.number) for version_range in dependency.ranges]
        matches[version.id] = "excluded" if False in checks else "matches" if checks and all(checks) else "unknown"
    return DependencyLookup(release=release, range_matches=matches)
