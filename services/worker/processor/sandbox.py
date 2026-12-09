import json
import socket
from typing import Literal

from modcontracts.report import Metadata
from modcontracts.source_report import SourceCompileResult, SourceScan
from .archive import INPUT_CAP, OUTPUT_CAP, InvalidArchive
from .candidate_builder import CANDIDATE_CAP


def request_sandbox(data: bytes, *, marker: bytes, limit: int) -> bytes:
    if len(data) > INPUT_CAP:
        raise InvalidArchive("archive_size_limit")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(115 if marker == b"B" else 90)
        connection.connect("/ipc/parser.sock")
        if marker:
            connection.sendall(marker)
        connection.sendall(data)
        connection.shutdown(socket.SHUT_WR)
        with connection.makefile("rb") as response:
            output = response.read(limit + 1)
    if not output or len(output) > limit:
        raise RuntimeError("parser_unavailable")
    return output


def request_analysis(data: bytes, *, marker: bytes = b"") -> dict:
    result = json.loads(request_sandbox(data, marker=marker, limit=OUTPUT_CAP))
    if "invalid" in result:
        raise InvalidArchive(result["invalid"])
    if result.get("unavailable"):
        raise RuntimeError("parser_unavailable")
    return result


def inspect(data: bytes) -> Metadata:
    return Metadata.model_validate(request_analysis(data)["metadata"])


def inspect_source(data: bytes) -> SourceScan:
    return SourceScan.model_validate(request_analysis(data, marker=b"S")["source_analysis"])


def compile_source(data: bytes) -> SourceCompileResult:
    return SourceCompileResult.model_validate(request_analysis(data, marker=b"C")["compile_check"])


def build_candidate(data: bytes) -> tuple[Literal["passed", "not_run", "failed"], str, bytes | None]:
    response = request_sandbox(data, marker=b"B", limit=CANDIDATE_CAP + 1)
    if response.startswith(b"JPK\x03\x04"):
        return "passed", "The Java 16 mod JAR was built and remapped for Forge 37.1.1.", response[1:]
    if response.startswith(b"E") and len(response) <= 2048:
        result = json.loads(response[1:])
        if result["status"] in ("not_run", "failed") and isinstance(result["detail"], str):
            return result["status"], result["detail"], None
    raise RuntimeError("builder_unavailable")
