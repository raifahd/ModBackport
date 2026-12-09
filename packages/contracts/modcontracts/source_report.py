from typing import Literal

from pydantic import Field

from .report import InputEvidence, ReportModel, Target, Verification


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


class SourceCompatibilityReport(ReportModel):
    schema_version: Literal[1] = 1
    target: Target = Field(default_factory=Target)
    input_evidence: InputEvidence
    source_analysis: SourceAnalysis
    verification: Verification = Field(default_factory=Verification)
