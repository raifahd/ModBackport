from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReportModel(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class Target(ReportModel):
    minecraft: Literal["1.17.1"] = "1.17.1"
    loader: Literal["forge"] = "forge"
    forge: Literal["37.1.1"] = "37.1.1"
    java: Literal[16] = 16


class InputEvidence(ReportModel):
    filename: str
    size: int
    sha256: str


class Dependency(ReportModel):
    owner: str
    id: str
    constraint: str | None = None
    required: bool | None = None
    side: str | None = None


class Mod(ReportModel):
    id: str
    version: str | None = None
    name: str | None = None


class JavaHeaderExample(ReportModel):
    path: str
    major: int


class JavaTargetHeaders(ReportModel):
    above_target_count: int
    examples: list[JavaHeaderExample]


class Metadata(ReportModel):
    loader: Literal["forge", "fabric", "neoforge", "ambiguous", "unknown"]
    loader_markers: list[str]
    sources: list[str]
    mods: list[Mod]
    manifest: dict[str, str]
    minecraft_constraints: list[str]
    loader_constraints: list[str]
    dependencies: list[Dependency]
    licences: list[str]
    class_major_by_location: dict[str, dict[int, int]]
    highest_class_major: int | None
    malformed_class_headers: int
    java_evidence: Literal["above_java_16", "headers_within_java_16", "unknown"]
    skipped: dict[str, int]
    java_target_headers: JavaTargetHeaders | None = None


class Download(ReportModel):
    filename: str
    url: str
    size: int
    primary: bool
    sha512: str | None = None


class Version(ReportModel):
    id: str
    number: str
    channel: Literal["release", "beta", "alpha"]
    url: str
    files: list[Download]


class Lookup(ReportModel):
    status: Literal["found", "not_found_on_modrinth", "identity_unknown", "unavailable"]
    match_method: Literal["user_selected", "file_hash"] | None = None
    project_id: str | None = None
    title: str | None = None
    checked_at: datetime | None = None
    reason: str | None = None
    retry_after: int | None = None
    versions: list[Version] = Field(default_factory=list)


class Finding(ReportModel):
    code: str
    severity: Literal["info", "warning", "error"]
    message: str
    evidence: list[str]


GameTestStatus = Literal["not_run", "passed", "failed"]


class Verification(ReportModel):
    build: Literal["not_run", "failed", "passed"] = "not_run"
    game_test: GameTestStatus = "not_run"


class RecoveredSource(ReportModel):
    size: int
    sha256: str


class CandidateArtifact(ReportModel):
    size: int
    sha256: str


class SourceChange(ReportModel):
    file: str = Field(max_length=1024)
    line: int = Field(ge=1)
    method: Literal[
        "parse", "withDefaultNamespace", "fromNamespaceAndPath", "tryBuild", "literal", "translatable", "empty", "registerKeyMappings",
        "targetJavaFml", "targetMinecraft", "targetForge",
    ]


class AdaptationResult(ReportModel):
    changes: list[SourceChange] = Field(max_length=1000)


class AdaptedSource(AdaptationResult):
    size: int
    sha256: str


class BuildReport(ReportModel):
    build_detail: str | None = None
    candidate: CandidateArtifact | None = None
    adaptation_detail: str | None = None
    adapted_source: AdaptedSource | None = None
    verification: Verification = Field(default_factory=Verification)
    game_test_recorded_at: datetime | None = None


class CompatibilityReport(BuildReport):
    schema_version: Literal[1] = 1
    target: Target = Field(default_factory=Target)
    input_evidence: InputEvidence
    official_release_lookup: Lookup
    metadata: Metadata
    recovery_detail: str | None = None
    recovered_source: RecoveredSource | None = None
    findings: list[Finding]
    limitations: list[str]
