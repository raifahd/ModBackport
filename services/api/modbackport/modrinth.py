import json
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from modcontracts.report import Download, Lookup, Version
from modcontracts.source_report import DependencyLookup, RangeMatch, SourceCompatibilityReport
from processor.candidate_builder import MOD_ID
from processor.version_ranges import includes_version
from .auth import Owner, origin, rate_limit, remote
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


def fetch(client: httpx.Client, path: str, params: dict[str, str] | None = None, *, body: dict | None = None):
    with client.stream("POST" if body is not None else "GET", path, params=params, json=body) as response:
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


class PackHashes(BaseModel):
    hashes: list[Annotated[str, Field(pattern=r"^[a-f0-9]{128}$")]] = Field(min_length=1, max_length=64)


class PackFileLookup(BaseModel):
    status: Literal["found", "not_found_on_modrinth", "identity_unknown"]
    version: str | None = None
    channel: Literal["release", "beta", "alpha"] | None = None
    url: str | None = None


def lookup_pack_files(hashes: list[str], *, transport: httpx.BaseTransport | None = None) -> dict[str, PackFileLookup]:
    body = {"hashes": list(dict.fromkeys(hashes)), "algorithm": "sha512"}
    with httpx.Client(
        base_url=MODRINTH_BASE.rstrip("/") + "/", headers={"User-Agent": MODRINTH_USER_AGENT}, timeout=5, transport=transport,
    ) as client:
        identities = fetch(client, "version_files", body=body)
        targets = fetch(client, "version_files/update", body={**body, "loaders": ["forge"], "game_versions": ["1.17.1"]})
    if not isinstance(identities, dict) or not isinstance(targets, dict):
        raise TypeError("invalid_bulk_response")
    results = {}
    for digest in body["hashes"]:
        original = identities.get(digest)
        if original is None:
            results[digest] = PackFileLookup(status="identity_unknown")
            continue
        identity = project_id(original["project_id"])
        target = targets.get(digest)
        if target is None:
            results[digest] = PackFileLookup(status="not_found_on_modrinth")
            continue
        if (
            target["project_id"] != identity or not isinstance(target["loaders"], list) or "forge" not in target["loaders"]
            or not isinstance(target["game_versions"], list) or "1.17.1" not in target["game_versions"]
        ):
            raise TypeError("invalid_bulk_target")
        version = project_id(target["id"])
        results[digest] = PackFileLookup(
            status="found", version=target["version_number"][:255], channel=target["version_type"],
            url=f"https://modrinth.com/mod/{identity}/version/{version}",
        )
    return results


@router.post("/modrinth/modpack-files", dependencies=[Depends(origin)], openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {"schema": PackHashes.model_json_schema()}}},
})
async def modpack_files(request: Request, owner: Owner) -> dict[str, PackFileLookup]:
    await run_in_threadpool(rate_limit, "modpack-lookup", str(owner.id), 12)
    data = bytearray()
    async for block in request.stream():
        if len(data) + len(block) > 10 * 1024:
            raise ApiError(413, "modpack_lookup_too_large", "Check up to 64 mod files per request.")
        data.extend(block)
    try:
        query = PackHashes.model_validate_json(data)
    except ValidationError:
        raise ApiError(422, "invalid_modpack_hashes", "Provide up to 64 SHA-512 file hashes.") from None
    try:
        return await run_in_threadpool(lookup_pack_files, query.hashes)
    except UpstreamError as error:
        headers = {"Retry-After": str(error.retry_after)} if error.retry_after is not None else None
        raise ApiError(503, error.reason, "Modrinth could not complete this check.", headers) from None
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise ApiError(503, "upstream_error", "Modrinth could not complete this check.") from None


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
