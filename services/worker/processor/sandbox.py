import json
import socket
from typing import Literal

from modcontracts.report import Metadata
from modcontracts.source_report import AdaptationResult, SourceCompileResult, SourceScan
from .archive import INPUT_CAP, OUTPUT_CAP, InvalidArchive
from .candidate_builder import CANDIDATE_CAP, build_result
from .launcher import ADAPTATION_OUTPUT, RECOVERY_CAP, RECOVERY_PATH, RECOVERY_TIMEOUT


def request_sandbox(
    data: bytes, *, marker: bytes, limit: int, path: str = "/ipc/parser.sock", timeout: int = 90,
) -> bytes:
    if len(data) > INPUT_CAP:
        raise InvalidArchive("archive_size_limit")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(timeout)
        connection.connect(path)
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


def adapt_source(data: bytes) -> tuple[AdaptationResult, bytes | None]:
    response = request_sandbox(data, marker=b"A", limit=ADAPTATION_OUTPUT)
    header_size = int.from_bytes(response[:4], "big")
    if not 0 < header_size <= OUTPUT_CAP or len(response) < 4 + header_size:
        raise RuntimeError("adaptation_unavailable")
    result = AdaptationResult.model_validate_json(response[4:4 + header_size])
    output = response[4 + header_size:]
    if bool(result.changes) != bool(output) or len(output) > INPUT_CAP or (output and not output.startswith(b"PK\x03\x04")):
        raise RuntimeError("adaptation_invalid_output")
    return result, output or None


def build_candidate(data: bytes) -> tuple[Literal["passed", "not_run", "failed"], str, bytes | None]:
    return build_result(request_sandbox(data, marker=b"B", limit=CANDIDATE_CAP + 1, timeout=115))


def recover_source(data: bytes) -> bytes:
    response = request_sandbox(data, marker=b"", limit=RECOVERY_CAP + 1, path=RECOVERY_PATH, timeout=2 * RECOVERY_TIMEOUT + 30)
    if response.startswith(b"JPK\x03\x04"):
        return response[1:]
    if response.startswith(b"E") and len(response) < 128:
        raise InvalidArchive(response[1:].decode("ascii", errors="replace"))
    raise RuntimeError("recovery_unavailable")
