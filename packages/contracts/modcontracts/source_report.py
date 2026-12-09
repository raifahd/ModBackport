from datetime import datetime
from typing import Literal

from pydantic import Field

from .report import InputEvidence, Lookup, ReportModel, Target, Verification


class SourceFinding(ReportModel):
    file: str
    line: int
    column: int
    code: str
    symbol: str


class SourceAnalysis(ReportModel):
    schemaVersion: Literal[1]
    minecraft: Literal["1.17.1"]
    forge: Literal["37.1.1"]
    mappings: Literal["official"]
    parsedFiles: int
    unparsedFiles: int
    findingCount: int
    findings: list[SourceFinding]
    limitations: list[str]


class SourceDeclaration(ReportModel):
    file: str
    line: int
    column: int
    loader: str
    owner: str
    id: str
    constraint: str
    required: bool


class SourceScan(SourceAnalysis):
    """Sandbox output. Public reports store assessed findings instead of raw declarations."""

    declarations: list[SourceDeclaration] = Field(default_factory=list)


class CompileDiagnostic(ReportModel):
    file: str
    line: int
    column: int
    severity: str
    message: str


class SourceCompileResult(ReportModel):
    status: Literal["passed", "failed", "not_run"]
    detail: str
    files: int
    errors: int
    diagnostics: list[CompileDiagnostic]


class ForgeDependency(ReportModel):
    mod_id: str
    ranges: list[str]


RangeMatch = Literal["matches", "excluded", "unknown"]


class DependencyLookup(ReportModel):
    release: Lookup
    range_matches: dict[str, RangeMatch]


class CandidateArtifact(ReportModel):
    size: int
    sha256: str


class SourceChange(ReportModel):
    file: str = Field(max_length=1024)
    line: int = Field(ge=1)
    method: Literal["parse", "withDefaultNamespace", "fromNamespaceAndPath"]


class AdaptationResult(ReportModel):
    changes: list[SourceChange] = Field(max_length=1000)


class AdaptedSource(AdaptationResult):
    size: int
    sha256: str


GameTestStatus = Literal["not_run", "passed", "failed"]


class SourceVerification(Verification):
    game_test: GameTestStatus = "not_run"


class SourceCompatibilityReport(ReportModel):
    schema_version: Literal[1] = 1
    target: Target = Field(default_factory=Target)
    input_evidence: InputEvidence
    source_analysis: SourceAnalysis
    forge_dependencies: list[ForgeDependency] = Field(default_factory=list)
    official_release_lookup: Lookup | None = None
    compile_check: SourceCompileResult | None = None
    build_detail: str | None = None
    candidate: CandidateArtifact | None = None
    adaptation_detail: str | None = None
    adapted_source: AdaptedSource | None = None
    verification: SourceVerification = Field(default_factory=SourceVerification)
    game_test_recorded_at: datetime | None = None
